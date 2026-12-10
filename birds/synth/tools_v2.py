"""The « tools » family of the Bird S retrain: native tool calling over the WHOLE catalogue, procedural and validated.

    PYTHONPATH=. .venv/bin/python scripts/build_tools_v2.py --out out/tools_v2 [--seed 0 --scale 1.0]

Every record is in the training format of ``jobs/bird_job.py`` (``birds/schema.py``: structured ``tool_calls``, the
model's own chat template does the rest) and in the prompt the server really sends: ``DEFAULT_SYSTEM`` + the person's
preferences block when there is one (``personal.block``) + the date line, the trained tools in their order then the
routed extras (``Agent.tools``: ``PRODUCT_TOOLS`` filtered), the earlier turns as the server renders them (an answer
then its « [Mémo de ce tour — …] », ``history.memo``), an attachment as its « [Fichier joint : …] » note.

Sub-families (``FAMILIES``; target counts at ``scale=1``, from the audit of 03/12/2026, at least 400 calls per tool):

- ``call``: one request, one exact schema-valid call, every tool of the catalogue (32), FR and EN (~35 % EN),
  typed the way people type (lower case, no accents, a typo away from the arguments, politeness), 30 % with a short
  reasoning trace in the user's language;
- ``loop``: call → the harness's own result text (``weather._text``, ``fx.convert_currency`` on synthetic rates,
  marked ``synthetic_result``) → a grounded 1-2 sentence answer whose every figure is in the result;
- ``followup``: an earlier turn (answer + memo) then « et à Lyon ? », « et en yens ? », « et sur 5 ans ? »: the
  argument changed, the others carried over; acknowledgments after a card answered without any call (live
  02/12/2026: « ok » → the weather again, 27 false positives); ``"loss": "last"`` keeps the memo out of the labels;
- ``parallel``: two calls in one turn (two towns, weather + currency, two kinds of places…);
- ``sequential``: read_file (a CSV the person attached) → make_chart from its exact figures;
- ``nocall``: the look-alikes a 4B model gets wrong that can be answered exactly by code (figures given by the
  person, a rate given, a sum, a share): no call, the computed answer;
- ``unavailable``: an action no tool does (book, send, pay, call, post) or a tool switched off here (run_python):
  said plainly, the nearest real tool offered, nothing pretended.

What needs written prose (no-tool answers to look-alikes, deck and mail contents, richer reasoning, paraphrases) is a
teacher job: ``birds/synth/tools_v2_teacher.py``, run by ``scripts/teacher_gen.py --family tools``.

Validation (``validate``): ``schema.errors``; each call to an offered tool, its arguments valid against the tool's
JSON schema (no unknown key, types, enums, bounds) and ``catalog.check_args``; every free-text argument grounded in
the person's words (folded), the codes and enums excepted; the answer's figures all in the tool results or the
request; no brand offence (``brandguard.check``), no CJK, no control markup; the contamination gate
(``contam_gate``) over every user turn. Duplicates (folded text + history) are dropped.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
import re
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from birds.synth import tools_v2_banks as B
from birds.tools import BIRD_TOOLS, PRODUCT_TOOLS

SOURCE, LICENSE = "bird_tools_v2", "apache-2.0"
SCHEMAS = {t["function"]["name"]: t for t in PRODUCT_TOOLS}
BIRD_NAMES = [t["function"]["name"] for t in BIRD_TOOLS]
RECALL_TOOLS = {"recall", "open_deliverable", "memory_lookup", "memory_forget"}
# tools whose arguments need written content (a deck, a mail body, code): the teacher's (tools_v2_teacher)
TEACHER_ONLY = {"draft_email", "make_slides", "make_document", "run_python"}
PER_TOOL = 450  # calls per tool at scale 1 (audit: at least 400 per catalogue entry)
TARGETS = {"loop": 2400, "followup": 3000, "parallel": 1500, "sequential": 600, "nocall": 1500, "unavailable": 1200}
THINK_SHARE = 0.3
EN_SHARE = 0.35
_DOW = {"fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
        "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}  # fmt: skip
_MONTHS = {"fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                  "novembre", "décembre"],
           "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                  "November", "December"]}  # fmt: skip


# ---------------------------------------------------------------- small helpers


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", str(text or "").replace("’", "'").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _strip_accents(text: str) -> str:
    t = unicodedata.normalize("NFKD", text)
    return "".join(c for c in t if not unicodedata.combining(c))


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _num(x: float, lang: str, digits: int = 1) -> str:
    """1.5 → « 1,5 » (fr) / « 1.5 » (en); integers without decimals; thousands with a space (fr) or a comma (en)."""
    if float(x).is_integer():
        s = f"{int(x):,}"
        return s.replace(",", " ") if lang == "fr" else s
    s = f"{x:,.{digits}f}"
    return s.replace(",", " ").replace(".", ",") if lang == "fr" else s


def elide(s: str) -> str:
    """« de impression » → « d'impression » (only before a vowel)."""
    return re.sub(r"\b(de|le|que) ([aeiouyéèêâîôûAEIOUYÉ])", lambda m: m[1][0] + "'" + m[2], s)


def _strip_article(s: str) -> str:
    return re.sub(r"^(?:le |la |les |l'|the )", "", s, flags=re.I)


@dataclass
class Ask:
    lang: str
    text: str
    calls: list[tuple[str, dict]]
    tid: str  # template id (a held-out unit for the eval split)
    sub: str = ""  # sub-kind inside the tool (kind / named / address…), for stats and checks
    attach: list[str] = field(default_factory=list)  # attached file names (the « [Fichier joint : …] » note)
    recall: bool = False  # the person's recall is on (the recall tools may be offered)


def call(name: str, args: dict) -> dict:
    return {"type": "function", "function": {"name": name, "arguments": args}}


# ---------------------------------------------------------------- the prompt the server sends

_WEEK = {"fr": _DOW["fr"], "en": _DOW["en"]}


def date_line(lang: str, now: datetime) -> str:
    """Same text as ``birds.web.backends.date_line`` (kept here: that module pulls the whole web stack)."""
    day, month = _WEEK[lang][now.weekday()], _MONTHS[lang][now.month - 1]
    if lang == "en":
        return f"Today: {day} {now.day} {month} {now.year} (Europe/Paris)."
    return f"Date du jour : {day} {now.day} {month} {now.year} (Europe/Paris)."


def system_prompt(lang: str, now: datetime, rng: random.Random) -> str:
    from birds.harness import personal
    from birds.sources.identity import DEFAULT_SYSTEM

    s = DEFAULT_SYSTEM[lang]
    if rng.random() < 0.15:  # the person's own settings (« Ce que Bird doit savoir de vous », « Comment répondre »)
        prefs = {"about": rng.choice(B.ABOUT_ME[lang]) if rng.random() < 0.7 else "",
                 "style": rng.choice(B.STYLE_ME[lang]) if rng.random() < 0.7 else ""}  # fmt: skip
        block = personal.block(prefs, lang)
        if block:
            s += "\n\n" + block
    return s + "\n\n" + date_line(lang, now)


def offered(needed: set[str], rng: random.Random, recall: bool = False, python: bool | None = None) -> list[dict]:
    """The tool block of one turn: the trained tools (run_python off in some deployments), then the extras the router
    brought in (the needed ones plus 0 to 4 others), in ``PRODUCT_TOOLS`` order as ``Agent.tools`` builds it."""
    names = set(BIRD_NAMES)
    if python is False or (python is None and "run_python" not in needed and rng.random() < 0.25):
        names.discard("run_python")
    extras = [n for n in SCHEMAS if n not in BIRD_NAMES and (recall or n not in RECALL_TOOLS)]
    k = rng.choice([0, 0, 1, 1, 2, 3, 4])
    names |= needed | set(rng.sample([n for n in extras if n not in needed], k))
    if recall and rng.random() < 0.5:
        names |= RECALL_TOOLS
    return [SCHEMAS[n] for n in SCHEMAS if n in names]


def attach_note(lang: str, name: str) -> str:
    return f"[{'Fichier joint' if lang == 'fr' else 'Attached file'} : {name}]"


# ---------------------------------------------------------------- how people type

POLITE = {
    "fr": (["Bonjour, ", "Salut ! ", "Dis-moi, ", "Stp ", "Rapidement : ", "Question : ", "Tu peux m'aider ? ",
            "Hello, ", "Coucou, ", "Bird, "],
           [" stp", " s'il te plaît", " merci", " svp", " merci d'avance", " 🙏", " (c'est urgent)"]),
    "en": (["Hi, ", "Hey, ", "Quick one: ", "Please, ", "Hello! ", "Bird, "],
           [", please", ", thanks", ", thank you", " pls", " (quick question)"]),
}  # fmt: skip


def _typo(text: str, keep: str, rng: random.Random) -> str:
    """Swap two letters inside one word that no argument uses (an argument is never mistyped here)."""
    words = text.split(" ")
    kept = set(fold(keep).split())
    idx = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha() and fold(w) not in kept]
    if not idx:
        return text
    i = rng.choice(idx)
    w = words[i]
    j = rng.randrange(1, len(w) - 2)
    words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2 :]
    return " ".join(words)


def surface(text: str, lang: str, rng: random.Random, keep: str = "") -> str:
    """One typing of a request: as written, or lower case, without accents, without its final mark, padded…"""
    t = text
    r = rng.random()
    if r < 0.12:
        pre, post = POLITE[lang]
        t = rng.choice(pre) + t[:1].lower() + t[1:]
    elif r < 0.2:
        t = t.rstrip(" ?!.") + rng.choice(POLITE[lang][1])
    if rng.random() < 0.18:
        t = t.lower()
    if lang == "fr" and rng.random() < 0.1:
        t = _strip_accents(t)
    if rng.random() < 0.12:
        t = t.rstrip(" ?!.")
    if rng.random() < 0.06:
        t = _typo(t, keep, rng)
    if rng.random() < 0.5 and not t.startswith(("Bonjour", "Salut", "Hi", "Hey", "Hello", "Coucou")):
        t = _cap(t)
    return " ".join(t.split())


# ---------------------------------------------------------------- one generator per tool
# Each returns an Ask: the request in the person's words and the exact call(s) it needs. Slot values come from
# tools_v2_banks; the arguments copy them (never a guess, never a fact added).


def _pick(rng: random.Random, templates: list[tuple[str, str]]) -> tuple[str, str]:
    return rng.choice(templates)


def g_weather(rng, lang):
    if lang == "fr":
        town = rng.choice(B.TOWNS_FR + [fr for fr, _ in B.WORLD])
        day = rng.choice(B.DAYS_FR + [""] * 4)
        with_day = [("wx1", "quel temps fera-t-il à {t} {d} ?"), ("wx2", "météo {t} {d}"),
                    ("wx3", "il va pleuvoir à {t} {d} ?"), ("wx4", "je dois prendre un parapluie {d} à {t} ?"),
                    ("wx5", "prévisions météo pour {t} {d}"), ("wx6", "quelle température à {t} {d} ?"),
                    ("wx7", "fera-t-il beau {d} à {t} ?"), ("wx8", "est-ce qu'il va neiger à {t} {d} ?"),
                    ("wx9", "y aura-t-il du vent à {t} {d} ?"), ("wx10", "{t} : quel temps {d} ?"),
                    ("wx11", "je vais à {t} {d}, il fera quel temps ?"), ("wx12", "la météo de {d} à {t} stp"),
                    ("wx13", "tu peux me donner la météo à {t} pour {d} ?"),
                    ("wx14", "on prévoit un pique-nique {d} à {t}, il fera beau ?"),
                    ("wx15", "faut-il un manteau {d} à {t} ?")]  # fmt: skip
        no_day = [("wx20", "quel temps fait-il à {t} ?"), ("wx21", "météo à {t}"),
                  ("wx22", "il fait combien à {t} en ce moment ?"), ("wx23", "la météo pour {t} s'il te plaît"),
                  ("wx24", "il pleut à {t} là ?")]  # fmt: skip
    else:
        fr_en = rng.choice(B.WORLD)
        town = rng.choice(B.TOWNS_EN + [fr_en[1]])
        day = rng.choice(B.DAYS_EN + [""] * 4)
        with_day = [("wxe1", "what's the weather in {t} {d}?"), ("wxe2", "will it rain in {t} {d}?"),
                    ("wxe3", "weather forecast for {t} {d}"), ("wxe4", "how cold will it be in {t} {d}?"),
                    ("wxe5", "do I need an umbrella in {t} {d}?"), ("wxe6", "is it going to snow in {t} {d}?"),
                    ("wxe7", "{t} weather {d}"), ("wxe8", "I'm heading to {t} {d}, what will the weather be like?"),
                    ("wxe9", "will it be windy in {t} {d}?"), ("wxe10", "should I bring a coat to {t} {d}?")]  # fmt: skip
        no_day = [("wxe20", "what's the weather like in {t}?"), ("wxe21", "weather in {t} right now"),
                  ("wxe22", "how warm is it in {t}?")]  # fmt: skip
    tid, tpl = _pick(rng, with_day if day else no_day)
    text = tpl.format(t=town, d=day).replace("  ", " ").strip()
    args = {"place": town}
    if day and day not in ("aujourd'hui", "today"):
        args["day"] = re.sub(r"^on ", "", day)
    return Ask(lang, text, [("get_weather", args)], tid)


def g_places(rng, lang):
    if lang == "fr":
        sing, plur, art, _key, _en = rng.choice([k for k in B.KINDS if k[0] not in ("dentiste", "parc")])
        r = rng.random()
        if r < 0.55:
            a, lm = rng.choice(B.LANDMARKS)
            near = rng.choice([lm, rng.choice(B.TOWNS_FR)])
            de = f"de {a} {lm}".replace("de le ", "du ").replace("de les ", "des ").replace("' ", "'") \
                if near == lm else f"de {near}"
            dans = f"à {near}" if near != lm else f"près {de}"
            tid, tpl = _pick(rng, [("pl1", "{p} près {de}"), ("pl2", "trouve-moi {art} {s} près {de}"),
                                   ("pl3", "où trouver {art} {s} {dans} ?"), ("pl4", "il y a {art} {s} près {de} ?"),
                                   ("pl5", "liste des {p} autour {de}"), ("pl6", "je cherche {art} {s} {dans}"),
                                   ("pl7", "montre-moi les {p} près {de} sur une carte"),
                                   ("pl8", "{art} {s} ouvert près {de} ?")])  # fmt: skip
            text = tpl.format(p=plur, s=sing, art=art, de=de, dans=dans)
            text = text.replace("autour de le ", "autour du ").replace("près de le ", "près du ")
            q = plur if "{p}" in tpl else sing
            return Ask(lang, text, [("find_places", {"query": q, "near": near})], tid, "kind")
        if r < 0.75:
            a, lm = rng.choice(B.LANDMARKS)
            full = f"{a} {lm}".replace("' ", "'")
            tid, tpl = _pick(rng, [("pl10", "où se trouve {f} ?"), ("pl11", "montre-moi {f} sur une carte"),
                                   ("pl12", "c'est où {f} ?"), ("pl13", "localise {f}")])  # fmt: skip
            return Ask(lang, tpl.format(f=full), [("find_places", {"query": lm})], tid, "named")
        if r < 0.85:
            st = rng.choice(B.STREETS)
            tid, tpl = _pick(rng, [("pl20", "montre-moi le {s} sur une carte"), ("pl21", "où est le {s} ?"),
                                   ("pl22", "affiche l'adresse {s} sur la carte")])  # fmt: skip
            return Ask(lang, tpl.format(s=st), [("find_places", {"query": st})], tid, "address")
        spots = rng.sample([lm for _a, lm in B.LANDMARKS[:22]], rng.randint(3, 4))
        listed = ", ".join(spots[:-1]) + " et " + spots[-1]
        tid, tpl, plan = rng.choice([("pl30", "mets sur une carte : {l}", None),
                                     ("pl31", "dans quel ordre visiter {l} ?", "order"),
                                     ("pl32", "quelles distances entre {l} ?", "distances"),
                                     ("pl33", "je veux voir {l} sur la même carte", None)])  # fmt: skip
        args = {"query": " ; ".join(spots)}
        if plan:
            args["plan"] = plan
        return Ask(lang, tpl.format(l=listed), [("find_places", args)], tid, "list")
    _s, _p, _a, _k, en = rng.choice([k for k in B.KINDS if k[4] not in ("EV charging stations", "coworking spaces")
                                     and k[0] not in ("dentiste", "parc")])
    if rng.random() < 0.7:
        near = rng.choice(B.LANDMARKS_EN + B.TOWNS_EN)
        tid, tpl = _pick(rng, [("ple1", "{k} near {n}"), ("ple2", "find {k} near {n}"),
                               ("ple3", "are there any {k} around {n}?"), ("ple4", "show me {k} close to {n} on a map"),
                               ("ple5", "where can I find {k} in {n}?")])  # fmt: skip
        return Ask(lang, tpl.format(k=en, n=near), [("find_places", {"query": en, "near": near})], tid, "kind")
    lm = rng.choice(B.LANDMARKS_EN)
    tid, tpl = _pick(rng, [("ple10", "where is {l}?"), ("ple11", "show {l} on a map"), ("ple12", "locate {l}")])
    return Ask(lang, tpl.format(l=lm), [("find_places", {"query": _strip_article(lm)})], tid, "named")


def g_route(rng, lang):
    towns = B.TOWNS_FR if lang == "fr" else ["Paris", "Lyon", "Marseille", "Bordeaux", "Lille", "Nantes", "Toulouse",
                                              "Strasbourg", "Nice", "Rennes", "Grenoble", "Dijon", "Montpellier"]
    a, b = rng.sample(towns, 2)
    if lang == "fr":
        mode_w, mode = rng.choice([("", None), ("", None), ("en voiture", "car"), ("à pied", "pedestrian"),
                                   ("à vélo", "bike")])  # fmt: skip
        tid, tpl = _pick(rng, [("rt1", "combien de temps {m} de {a} à {b} ?"), ("rt2", "itinéraire {a} {b} {m}"),
                               ("rt3", "quelle distance entre {a} et {b} {m} ?"),
                               ("rt4", "trajet de {a} à {b} {m}, ça prend combien ?"),
                               ("rt5", "je vais de {a} à {b} {m}, c'est long ?"),
                               ("rt6", "calcule le trajet {m} entre {a} et {b}")])  # fmt: skip
    else:
        mode_w, mode = rng.choice([("", None), ("", None), ("by car", "car"), ("on foot", "pedestrian"),
                                   ("by bike", "bike")])  # fmt: skip
        tid, tpl = _pick(rng, [("rte1", "how long does it take {m} from {a} to {b}?"),
                               ("rte2", "route from {a} to {b} {m}"), ("rte3", "distance between {a} and {b} {m}"),
                               ("rte4", "how far is {b} from {a} {m}?")])  # fmt: skip
    text = " ".join(tpl.format(a=a, b=b, m=mode_w).split()).replace(" ?", " ?")
    args = {"from": a, "to": b}
    if mode:
        args["mode"] = mode
    return Ask(lang, text, [("route_travel", args)], tid)


def g_company(rng, lang):
    if rng.random() < 0.2:
        name = rng.choice(B.SIRENS + B.SIRETS)
        tpls = [("co20", "c'est quelle entreprise, le {n} ?"), ("co21", "à qui correspond le numéro {n} ?"),
                ("co22", "fiche de l'entreprise {n}")] if lang == "fr" else \
            [("coe20", "which company is {n}?"), ("coe21", "look up the French company number {n}")]
    else:
        name = rng.choice(B.COMPANIES)
        tpls = [("co1", "fiche entreprise de {n}"), ("co2", "quel est le SIREN de {n} ?"),
                ("co3", "où est le siège de {n} ?"), ("co4", "infos légales sur la société {n}"),
                ("co5", "{n} : chiffre d'affaires et effectif ?"), ("co6", "cherche l'entreprise {n} dans le registre"),
                ("co7", "c'est quoi l'activité de la société {n} ?"), ("co8", "qui dirige {n} ?"),
                ("co9", "mon nouveau fournisseur c'est {n}, tu peux vérifier l'entreprise ?")] if lang == "fr" else \
            [("coe1", "company details for {n}"), ("coe2", "what is the SIREN of {n}?"),
             ("coe3", "where is {n} headquartered?"), ("coe4", "look up the French company {n}"),
             ("coe5", "revenue and headcount of {n}?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(n=name), [("find_company", {"name": name})], tid)


def g_fx(rng, lang):
    cur_a, cur_b = rng.sample([c for c in B.CURRENCIES if c[2] != "EUR"], 2)
    eur = ("euros", "euros", "EUR")
    src, dst = (cur_a, eur) if rng.random() < 0.6 else ((eur, cur_a) if rng.random() < 0.6 else (cur_a, cur_b))
    amt_t, amt = rng.choice(B.AMOUNTS if lang == "fr" else B.AMOUNTS_EN)
    if lang == "fr":
        tid, tpl = _pick(rng, [("fx1", "combien font {a} {s} en {d} ?"), ("fx2", "convertis {a} {s} en {d}"),
                               ("fx3", "{a} {s} ça fait combien en {d} ?"), ("fx4", "{a} {s} en {d}"),
                               ("fx5", "j'ai une facture de {a} {s}, combien en {d} ?"),
                               ("fx6", "quel est le cours {s} {d} ?"),
                               ("fx7", "le billet coûte {a} {s}, ça fait combien en {d} ?")])  # fmt: skip
        text = tpl.format(a=amt_t, s=src[0], d=dst[0])
    else:
        tid, tpl = _pick(rng, [("fxe1", "convert {a} {s} to {d}"), ("fxe2", "how much is {a} {s} in {d}?"),
                               ("fxe3", "{a} {s} to {d}"), ("fxe4", "what's the {s} to {d} rate?"),
                               ("fxe5", "the hotel costs {a} {s}, how much is that in {d}?")])  # fmt: skip
        text = tpl.format(a=amt_t, s=src[1], d=dst[1])
    args = {"from": src[2], "to": dst[2]}
    if "{a}" in tpl:
        args = {"amount": amt, **args}
    return Ask(lang, text, [("convert_currency", args)], tid)


def _fr_date(d: date) -> str:
    return f"{d.day if d.day > 1 else '1er'} {_MONTHS['fr'][d.month - 1]} {d.year}"


def _en_date(d: date) -> str:
    return f"{_MONTHS['en'][d.month - 1]} {d.day}, {d.year}"


def g_calendar(rng, lang):
    year = rng.choice([2026, 2027, 2028])
    month = rng.randrange(1, 13)
    d0 = date(2027, 1, 4) + timedelta(days=rng.randrange(0, 600))
    r = rng.random()
    fr = lang == "fr"
    if r < 0.2:
        tid, tpl = _pick(rng, [("ca1", "quels sont les jours fériés en {y} ?"), ("ca2", "jours fériés {y}"),
                               ("ca3", "liste des jours fériés de {y} en France")] if fr else
                         [("cae1", "French public holidays in {y}"), ("cae2", "what are the bank holidays in {y} in France?")])  # fmt: skip
        args = {"period": str(year)}
        if fr and rng.random() < 0.25:
            zw, z = rng.choice([("en Alsace-Moselle", "alsace-moselle"), ("en Guadeloupe", "guadeloupe"),
                                ("à La Réunion", "la-reunion"), ("en Martinique", "martinique")])  # fmt: skip
            return Ask(lang, f"jours fériés {year} {zw}", [("work_calendar", {**args, "zone": z})], "ca4")
        if not fr and rng.random() < 0.3:
            zw, z = rng.choice([("in Germany", "DE"), ("in Spain", "ES"), ("in the UK", "GB"), ("in Italy", "IT")])
            return Ask(lang, f"public holidays {zw} in {year}", [("work_calendar", {**args, "zone": z})], "cae4")
        return Ask(lang, tpl.format(y=year), [("work_calendar", args)], tid)
    if r < 0.4:
        mw = _MONTHS[lang][month - 1]
        tid, tpl = _pick(rng, [("ca10", "combien de jours ouvrés en {m} {y} ?"), ("ca11", "jours ouvrés de {m} {y}"),
                               ("ca12", "il y a combien de jours travaillés en {m} {y} ?")] if fr else
                         [("cae10", "how many working days in {m} {y}?"), ("cae11", "working days in {m} {y}")])  # fmt: skip
        return Ask(lang, tpl.format(m=mw, y=year), [("work_calendar", {"period": f"{year}-{month:02d}"})], tid)
    if r < 0.55:
        dw = _fr_date(d0) if fr else _en_date(d0)
        tid, tpl = _pick(rng, [("ca20", "le {d}, c'est quel jour de la semaine ?"), ("ca21", "quel jour tombe le {d} ?"),
                               ("ca22", "le {d} est-il férié ?")] if fr else
                         [("cae20", "what day of the week is {d}?"), ("cae21", "is {d} a public holiday in France?")])  # fmt: skip
        return Ask(lang, tpl.format(d=dw), [("work_calendar", {"period": d0.isoformat()})], tid)
    if r < 0.7:
        n = rng.choice([5, 10, 15, 20, 30, 45, 60])
        dw = _fr_date(d0) if fr else _en_date(d0)
        tid, tpl = _pick(rng, [("ca30", "quelle date dans {n} jours ouvrés à partir du {d} ?"),
                               ("ca31", "{d} + {n} jours ouvrés, ça tombe quand ?"),
                               ("ca32", "délai de {n} jours ouvrés à compter du {d} : date limite ?")] if fr else
                         [("cae30", "what date is {n} working days after {d}?"),
                          ("cae31", "{n} business days from {d}?")])  # fmt: skip
        return Ask(lang, tpl.format(n=n, d=dw), [("work_calendar", {"period": d0.isoformat(), "add_days": n})], tid)
    if r < 0.8:
        d1 = d0 + timedelta(days=rng.randrange(10, 80))
        a, b = (_fr_date(d0), _fr_date(d1)) if fr else (_en_date(d0), _en_date(d1))
        tid, tpl = _pick(rng, [("ca40", "combien de jours ouvrés entre le {a} et le {b} ?"),
                               ("ca41", "jours ouvrés du {a} au {b}")] if fr else
                         [("cae40", "how many working days between {a} and {b}?")])  # fmt: skip
        return Ask(lang, tpl.format(a=a, b=b), [("work_calendar", {"period": d0.isoformat(), "until": d1.isoformat()})],
                   tid)
    if fr:
        if rng.random() < 0.5:
            zone = rng.choice(["A", "B", "C"])
            sy = rng.choice(["2026-2027", "2027-2028"])
            tid, tpl = _pick(rng, [("ca50", "vacances scolaires zone {z} {s}"),
                                   ("ca51", "quelles sont les vacances scolaires de la zone {z} en {s} ?")])  # fmt: skip
            return Ask(lang, tpl.format(z=zone, s=sy), [("work_calendar", {"period": sy, "school": zone})], tid)
        city = rng.choice(["Rennes", "Lyon", "Toulouse", "Bordeaux", "Lille", "Nantes", "Grenoble", "Montpellier"])
        tid, tpl = _pick(rng, [("ca52", "c'est quand les prochaines vacances scolaires à {c} ?"),
                               ("ca53", "prochaines vacances scolaires académie de {c}")])  # fmt: skip
        return Ask(lang, tpl.format(c=city), [("work_calendar", {"period": "prochaines", "school": city})], tid)
    zone = rng.choice(["A", "B", "C"])
    return Ask(lang, f"French school holidays for zone {zone} in 2026-2027",
               [("work_calendar", {"period": "2026-2027", "school": zone})], "cae50")


def g_entity(rng, lang):
    e = rng.choice(B.ENTITIES if lang == "fr" else B.ENTITIES_EN)
    name = _strip_article(e)
    tpls = [("en1", "fiche Wikipédia de {e}"), ("en2", "présente-moi {e} en quelques faits clés"),
            ("en3", "donne-moi la fiche de {e}"), ("en4", "quelques infos sur {e} avec une photo"),
            ("en5", "résumé Wikipédia : {e}")] if lang == "fr" else \
        [("ene1", "Wikipedia card for {e}"), ("ene2", "give me the key facts about {e}"),
         ("ene3", "quick profile of {e} with a picture")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(e=e), [("lookup_entity", {"name": name})], tid)


def g_stats(rng, lang):
    i_fr, i_en, key = rng.choice(B.INDICATORS)
    fr = lang == "fr"
    n = rng.choice([1, 1, 2, 2, 3])
    idx = rng.sample(range(len(B.COUNTRIES_FR)), n)
    places = [(B.COUNTRIES_FR if fr else B.COUNTRIES_EN)[i] for i in idx]
    since_w, since = rng.choice([("", None)] * 2 + [(f"depuis {y}" if fr else f"since {y}", y) for y, _ in B.SINCE])
    pl = (", ".join(places[:-1]) + (" et " if fr else " and ") + places[-1]) if n > 1 else places[0]
    if fr:
        tid, tpl = _pick(rng, [("st1", "courbe du {i} en {p} {s}"), ("st2", "évolution {de} {i} en {p} {s}"),
                               ("st3", "montre-moi les chiffres officiels du {i} en {p} {s}"),
                               ("st4", "compare le {i} : {p} {s}"), ("st5", "statistiques {i} {p} {s}")])  # fmt: skip
        art_i = i_fr
        text = tpl.format(i=art_i, p=pl, s=since_w, de="du")
        text = re.sub(r"\bdu (?=[aeiouyéè])", "de l'", text).replace("le (?=[aeiou])", "l'")
        text = re.sub(r"\ble (?=[aeiouyéè])", "l'", text).replace("en Pays-Bas", "aux Pays-Bas") \
            .replace("en États-Unis", "aux États-Unis").replace("en Royaume-Uni", "au Royaume-Uni") \
            .replace("en Japon", "au Japon").replace("en Canada", "au Canada").replace("en Danemark", "au Danemark") \
            .replace("en Portugal", "au Portugal")
        if n > 1:
            text = re.sub(r" en (?=[A-ZÉ])", " : ", text, count=1)
    else:
        tid, tpl = _pick(rng, [("ste1", "{i} in {p} {s}"), ("ste2", "chart the {i} of {p} {s}"),
                               ("ste3", "official {i} figures for {p} {s}"), ("ste4", "compare {i}: {p} {s}")])  # fmt: skip
        text = tpl.format(i=i_en, p=pl, s=since_w)
    args = {"indicator": key}
    if not (n == 1 and places[0] == "France" and rng.random() < 0.5):
        args["places"] = ", ".join(places)
    elif "France" not in text:
        args["places"] = "France"
    if since:
        args["since"] = since
    return Ask(lang, " ".join(text.split()), [("get_statistics", args)], tid)


def g_tenders(rng, lang):
    kw = rng.choice(B.TENDER_KW)
    where = rng.choice(B.TENDER_WHERE + [""] * 3)
    days_w, days = rng.choice([("", None)] * 3 + B.TENDER_DAYS)
    loc = (f"dans le {where}" if where.isdigit() else f"en {where}") if where else ""
    loc = loc.replace("en Nord", "dans le Nord").replace("en Rhône", "dans le Rhône").replace("en Gironde", "en Gironde")
    if lang == "fr":
        tid, tpl = _pick(rng, [("te1", "appels d'offres {k} {w} {d}"), ("te2", "marchés publics ouverts pour {k} {w} {d}"),
                               ("te3", "trouve des appels d'offres pour du {k} {w} {d}"),
                               ("te4", "y a-t-il des marchés publics de {k} {w} {d} ?"),
                               ("te5", "BOAMP : {k} {w} {d}")])  # fmt: skip
        text = elide(tpl.format(k=kw, w=loc, d=days_w))
    else:
        tid, tpl = _pick(rng, [("tee1", "French public tenders for {k} {w}"), ("tee2", "open calls for tenders: {k} {w}")])
        text = tpl.format(k=kw, w=f"in {where}" if where and not where.isdigit() else "")
        days = None
    args = {"query": kw}
    if where and (lang == "fr" or not where.isdigit()):
        args["where"] = where
    if days:
        args["days"] = days
    return Ask(lang, " ".join(text.split()), [("find_tenders", args)], tid)


def g_papers(rng, lang):
    if rng.random() < 0.2:
        doi = rng.choice(B.DOIS)
        tid, tpl = _pick(rng, [("pa20", "vérifie le DOI {d}"), ("pa21", "c'est quel article, le {d} ?")] if lang == "fr"
                         else [("pae20", "check the DOI {d}"), ("pae21", "which paper is {d}?")])  # fmt: skip
        return Ask(lang, tpl.format(d=doi), [("find_papers", {"query": doi, "source": "crossref"})], tid)
    topic = rng.choice(B.PAPER_TOPICS if lang == "fr" else B.PAPER_TOPICS_EN)
    order_w, order = rng.choice([("", None), ("", None), ("les plus cités", "cited"), ("récentes", "recent")]
                                if lang == "fr" else [("", None), ("most cited", "cited"), ("recent", "recent")])  # fmt: skip
    if lang == "fr":
        tid, tpl = _pick(rng, [("pa1", "publications scientifiques {o} sur {t}"), ("pa2", "articles {o} sur {t}"),
                               ("pa3", "trouve des études {o} sur {t}"),
                               ("pa4", "quelles sont les publications {o} sur {t} ?")])  # fmt: skip
    else:
        tid, tpl = _pick(rng, [("pae1", "{o} papers on {t}"), ("pae2", "find {o} research on {t}"),
                               ("pae3", "scholarly articles about {t}")])  # fmt: skip
    args = {"query": topic}
    if order and "{o}" in tpl:
        args["order"] = order
    else:
        order_w = ""
    return Ask(lang, " ".join(tpl.format(o=order_w, t=topic).split()), [("find_papers", args)], tid)


def g_commune(rng, lang):
    if rng.random() < 0.25:
        st = rng.choice(B.STREETS)
        tid, tpl = _pick(rng, [("cm20", "normalise cette adresse : {s}"), ("cm21", "vérifie l'adresse {s}")]
                         if lang == "fr" else [("cme20", "normalise this French address: {s}")])
        return Ask(lang, tpl.format(s=st), [("find_commune", {"name": st})], tid)
    c = rng.choice(B.COMMUNES)
    tpls = [("cm1", "code INSEE de {c}"), ("cm2", "code postal de {c}"), ("cm3", "fiche de la commune de {c}"),
            ("cm4", "{c} c'est dans quel département ?"), ("cm5", "quel est le code commune de {c} ?")] \
        if lang == "fr" else [("cme1", "postcode of {c}"), ("cme2", "which département is {c} in?"),
                              ("cme3", "INSEE code for {c}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c), [("find_commune", {"name": c})], tid)


def g_quote(rng, lang):
    n = rng.choice([1, 1, 1, 2, 3])
    syms = rng.sample(B.QUOTES, n)
    rng_fr, rng_en, code = rng.choice([("", "", None)] * 2 + B.QUOTE_RANGES)
    fr = lang == "fr"
    listed = (", ".join(syms[:-1]) + (" et " if fr else " and ") + syms[-1]) if n > 1 else syms[0]
    if fr:
        tpls = [("qu1", "cours de {s} {r}"), ("qu2", "où en est {s} {r} ?"), ("qu3", "graphique du cours de {s} {r}"),
                ("qu4", "combien vaut {s} en ce moment ?"), ("qu5", "performance de {s} {r}")] if n == 1 else \
            [("qu10", "compare {s} {r}"), ("qu11", "compare les cours de {s} {r}")]  # fmt: skip
        tid, tpl = _pick(rng, tpls)
        text = tpl.format(s=listed, r=rng_fr if "{r}" in tpl else "")
    else:
        tpls = [("que1", "{s} share price {r}"), ("que2", "how is {s} doing {r}?"), ("que3", "chart {s} {r}")] \
            if n == 1 else [("que10", "compare {s} {r}")]
        tid, tpl = _pick(rng, tpls)
        text = tpl.format(s=listed, r=rng_en)
    args = {"symbols": ", ".join(syms)}
    if code and "{r}" in tpl:
        args["range"] = code
    return Ask(lang, " ".join(text.split()), [("get_quote", args)], tid)


def g_plot(rng, lang):
    expr, word = rng.choice(B.PLOTS)
    rg = rng.choice([""] * 2 + B.PLOT_RANGES)
    fr = lang == "fr"
    if fr:
        tid, tpl = _pick(rng, [("pf1", "trace {e}"), ("pf2", "dessine la courbe de {e}"),
                               ("pf3", "graphe de f(x) = {e}"), ("pf4", "trace la fonction {e}"),
                               ("pf5", "représente {e} graphiquement")])  # fmt: skip
        text = tpl.format(e=expr)
        if rg:
            text += f" sur [{rg.replace(':', ' ; ')}]"
    else:
        tid, tpl = _pick(rng, [("pfe1", "plot {e}"), ("pfe2", "graph y = {e}"), ("pfe3", "draw the curve of {e}")])
        text = tpl.format(e=expr) + (f" from {rg.split(':')[0]} to {rg.split(':')[1]}" if rg else "")
    if expr.startswith("r =") and tid in ("pf3", "pfe2"):
        text = (f"trace la courbe polaire {expr}" if fr else f"plot the polar curve {expr}")
    args = {"expr": expr}
    if rg:
        args["range"] = rg
    extra = rng.random()
    if extra < 0.15 and not expr.startswith("r ="):
        text += " avec sa dérivée" if fr else " with its derivative"
        args["derivative"] = "yes"
    elif extra < 0.25 and not expr.startswith("r =") and ";" not in expr:
        at = rng.choice(["1", "2", "0.5", "3"])
        text += f" et donne sa valeur en x = {at}" if fr else f" and give its value at x = {at}"
        args["at"] = at
    elif extra < 0.3 and expr in ("exp(x)", "ln(x)", "sqrt(x)"):
        text += " en échelle log" if fr else " on a log scale"
        args["scale"] = "logy" if expr == "exp(x)" else "logx"
    return Ask(lang, text, [("plot_function", args)], tid)


def g_identifier(rng, lang):
    kind, pool = rng.choice([("iban", B.IBANS), ("siret", B.SIRETS), ("vat", B.VATS), ("siren", B.SIRENS)])
    v = rng.choice(pool)
    fr = lang == "fr"
    word = {"iban": "IBAN", "siret": "SIRET", "vat": "numéro de TVA" if fr else "VAT number", "siren": "SIREN"}[kind]
    tpls = [("id1", "vérifie cet {w} : {v}"), ("id2", "l'{w} {v} est-il valide ?"), ("id3", "{v} c'est un {w} valide ?"),
            ("id4", "contrôle le {w} {v} avant que je paie"), ("id5", "est-ce que {v} est correct ?")] if fr else \
        [("ide1", "check this {w}: {v}"), ("ide2", "is {v} a valid {w}?"), ("ide3", "validate {w} {v}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    text = tpl.format(w=word, v=v).replace("cet SIRET", "ce SIRET").replace("cet SIREN", "ce SIREN") \
        .replace("cet numéro", "ce numéro").replace("l'SIRET", "le SIRET").replace("l'SIREN", "le SIREN") \
        .replace("l'numéro", "le numéro").replace("un IBAN valide", "un IBAN valide")
    args = {"value": v}
    if tid not in ("id5",):
        args["kind"] = kind
    return Ask(lang, text, [("check_identifier", args)], tid)


def g_water(rng, lang):
    c = rng.choice(B.COMMUNES)
    tpls = [("wa1", "l'eau du robinet est-elle potable à {c} ?"), ("wa2", "qualité de l'eau à {c}"),
            ("wa3", "dernier contrôle de l'eau potable à {c}"), ("wa4", "nitrates dans l'eau du robinet à {c} ?"),
            ("wa5", "on peut boire l'eau du robinet à {c} ?")] if lang == "fr" else \
        [("wae1", "is the tap water safe in {c}?"), ("wae2", "tap water quality in {c}"),
         ("wae3", "latest drinking water test for {c}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c), [("water_quality", {"commune": c})], tid)


def g_air(rng, lang):
    """The air and the pollens at a place (air_quality): a town, in France or abroad."""
    c = rng.choice(B.TOWNS_FR if lang == "fr" else B.TOWNS_EN)
    tpls = [("aq1", "quelle qualité de l'air à {c} en ce moment ?"), ("aq2", "pollution de l'air à {c} demain"),
            ("aq3", "y a-t-il des pollens à {c} cette semaine ?"), ("aq4", "indice de qualité de l'air à {c}"),
            ("aq5", "particules fines à {c} aujourd'hui")] if lang == "fr" else \
        [("aqe1", "air quality in {c} right now"), ("aqe2", "pollen forecast for {c}"),
         ("aqe3", "is the air polluted in {c} today?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c), [("air_quality", {"place": c})], tid)


def g_risks(rng, lang):
    """Known natural and technological risks of a French commune (natural_risks, Géorisques)."""
    c = rng.choice(B.COMMUNES)
    tpls = [("rk1", "quels risques naturels à {c} ?"), ("rk2", "risque d'inondation à {c}"),
            ("rk3", "{c} est-elle en zone sismique ?"), ("rk4", "risques naturels et technologiques à {c}"),
            ("rk5", "radon et argiles à {c}")] if lang == "fr" else \
        [("rke1", "natural risks in {c}"), ("rke2", "flood risk in {c}"),
         ("rke3", "is {c} in an earthquake zone?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c), [("natural_risks", {"place": c})], tid)


def g_energy(rng, lang):
    """The electricity mix now (energy_now): the grid's carbon now, or a heavy use to place in the greener hours."""
    fr = lang == "fr"
    when = rng.choice(["next", "next", "tonight", "today", "tomorrow"])
    words = {"tonight": ("ce soir", "tonight"), "today": ("aujourd'hui", "later today"),
             "tomorrow": ("demain", "tomorrow")}  # fmt: skip
    if when == "next":
        tpls = [("eg1", "l'électricité est verte en ce moment ?"), ("eg2", "le réseau électrique est décarboné là ?"),
                ("eg3", "combien de CO2 par kWh en ce moment en France ?"), ("eg4", "c'est une heure verte maintenant ?"),
                ("eg5", "le mix électrique français actuellement")] if fr else \
            [("ege1", "is the French grid green right now?"), ("ege2", "carbon intensity of French electricity now"),
             ("ege3", "is it a good time to use electricity now?")]  # fmt: skip
        tid, text = _pick(rng, tpls)
    else:
        w = words[when][0 if fr else 1]
        tpls = [("eg6", "quand lancer la machine à laver {w} ?"), ("eg7", "à quelle heure recharger ma voiture {w} ?"),
                ("eg8", "quand l'électricité sera la plus verte {w} ?"),
                ("eg9", "meilleur moment pour le lave-vaisselle {w} ?")] if fr else \
            [("ege4", "when should I run the dishwasher {w}?"), ("ege5", "when is the grid greenest {w}?")]  # fmt: skip
        tid, tpl = _pick(rng, tpls)
        text = tpl.format(w=w)
    return Ask(lang, text, [("energy_now", {"when": when})], tid)


def g_demarche(rng, lang):
    """« Vos droits et démarches »: an administrative need in France, the official fiche as the card; the query keeps
    the need's words, the situation is set only when the person says it."""
    fr = lang == "fr"
    need, query = rng.choice(B.DEMARCHE_FR if fr else B.DEMARCHE_EN)
    tpls = [("dv1", "comment {n} ?"), ("dv2", "quelles étapes pour {n} ?"), ("dv3", "je dois {n}, je fais comment"),
            ("dv4", "les papiers à fournir pour {n} ?"), ("dv5", "il me faut quel formulaire pour {n} ?"),
            ("dv6", "{s}, comment {n} ?")] if fr else \
        [("dve1", "how do I {n}?"), ("dve2", "what are the steps to {n}?"), ("dve3", "which forms do I need to {n}?"),
         ("dve4", "{s}: how do I {n}?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    args = {"query": query}
    said, sit = rng.choice(B.DEMARCHE_SIT_FR if fr else B.DEMARCHE_SIT_EN)
    if "{s}" in tpl:
        args["situation"] = sit
    text = tpl.format(n=need, s=_cap(said))
    return Ask(lang, text, [("find_demarche", args)], tid)


def g_recipe(rng, lang):
    """A recipe to cook: the dish's own name as the query, the number of people only when the person says one."""
    fr = lang == "fr"
    n = rng.choice(B.RECIPE_SERVINGS)
    if fr:
        d, a = rng.choice(B.RECIPE_FR)
        de = "d'" if d[0] in "aeiouyhéèê" else "de "
        tpls = [("rc1", "t'aurais une recette {de}{d} ?"), ("rc2", "la recette pour {a}, s'il te plaît"),
                ("rc3", "comment on prépare {a} ?"), ("rc4", "comment cuisiner {a} ?"),
                ("rc5", "il me faut une recette {de}{d} pour {n} personnes"),
                ("rc6", "j'aimerais cuisiner {a} ce soir, tu as une recette ?"),
                ("rc7", "recette {de}{d} pour {n}"), ("rc8", "une bonne recette {de}{d} maison")]  # fmt: skip
    else:
        d = a = rng.choice(B.RECIPE_EN)
        de = ""
        tpls = [("rce1", "got a recipe for {d}?"), ("rce2", "how do you make {d}?"),
                ("rce3", "{d} recipe for {n} people"), ("rce4", "I'd like to cook {d} tonight, do you have a recipe?"),
                ("rce5", "what's a good recipe for {d}?"), ("rce6", "recipe for {d}, serves {n}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    args = {"query": d}
    if "{n}" in tpl:
        args["servings"] = n
    return Ask(lang, tpl.format(d=d, a=a, de=de, n=n), [("find_recipe", args)], tid)


def g_brief(rng, lang):
    fr = lang == "fr"
    day = rng.choice(["today", "today", "tomorrow"])
    town = rng.choice(B.TOWNS_FR if fr else B.TOWNS_EN) if rng.random() < 0.5 else ""
    markets = rng.random() < 0.2
    if fr:
        dw = "de demain" if day == "tomorrow" else rng.choice(["du jour", "du matin", ""])
        tid, tpl = _pick(rng, [("br1", "mon brief {d}"), ("br2", "fais-moi le brief {d}"), ("br3", "le point {d} stp"),
                               ("br4", "brief {d}")])  # fmt: skip
        text = tpl.format(d=dw) + (f" pour {town}" if town else "") + (" sans les marchés" if markets else "")
    else:
        dw = "tomorrow's" if day == "tomorrow" else rng.choice(["my morning", "today's"])
        tid, tpl = _pick(rng, [("bre1", "{d} brief"), ("bre2", "give me {d} briefing")])
        text = tpl.format(d=dw) + (f" for {town}" if town else "") + (" without the markets" if markets else "")
    args = {"day": day}
    if town:
        args["place"] = town
    if markets:
        args["markets"] = "no"
    return Ask(lang, " ".join(text.split()), [("get_brief", args)], tid)


def g_about(rng, lang):
    about = rng.choice(["bird", "company", "founder", "contact"])
    text = rng.choice((B.ABOUT_FR if lang == "fr" else B.ABOUT_EN)[about])
    text = text + (" ?" if lang == "fr" and not text.startswith(("présente", "dis-", "parle", "tu peux", "comment",
                                                                   "contact", "je suis")) else "")
    return Ask(lang, text, [("about_bird", {"about": about})], f"ab_{about}")


def g_draw(rng, lang):
    subj = rng.choice(B.DRAW_FR if lang == "fr" else B.DRAW_EN)
    st_fr, st_en, style = rng.choice([("", "", None)] * 3 + B.DRAW_STYLES)
    if lang == "fr":
        tid, tpl = _pick(rng, [("dr1", "dessine {s} {st}"), ("dr2", "fais-moi un dessin : {s} {st}"),
                               ("dr3", "tu peux dessiner {s} {st} ?"), ("dr4", "illustre {s} {st}"),
                               ("dr5", "un petit dessin de {s} {st} pour ma fille")])  # fmt: skip
        text = tpl.format(s=subj, st=st_fr).replace("de un ", "d'un ").replace("de une ", "d'une ")
        text = text.replace("de deux", "de deux")
    else:
        tid, tpl = _pick(rng, [("dre1", "draw {s} {st}"), ("dre2", "make a drawing of {s} {st}"),
                               ("dre3", "can you sketch {s} {st}?")])  # fmt: skip
        text = tpl.format(s=subj, st=st_en)
    args = {"subject": subj}
    if style:
        args["style"] = style
    return Ask(lang, " ".join(text.split()).replace(" ?", " ?"), [("draw_scene", args)], tid)


CHART_SETS = {  # (what, labels, the units that fit it)
    "fr": [("ventes", ["janvier", "février", "mars", "avril"], ["", "€", "k€"]),
           ("inscriptions", ["T1", "T2", "T3", "T4"], [""]),
           ("chiffre d'affaires", ["2022", "2023", "2024", "2025"], ["€", "k€"]),
           ("visites", ["lundi", "mardi", "mercredi", "jeudi"], [""]),
           ("tickets", ["Paris", "Lyon", "Lille", "Nantes"], [""]),
           ("budget", ["salaires", "loyer", "marketing", "IT"], ["€", "k€"]),
           ("taux de réussite", ["groupe A", "groupe B", "groupe C"], ["%"])],
    "en": [("sales", ["January", "February", "March", "April"], ["", "$"]),
           ("sign-ups", ["Q1", "Q2", "Q3", "Q4"], [""]),
           ("revenue", ["2022", "2023", "2024", "2025"], ["$"]),
           ("budget", ["salaries", "rent", "marketing", "IT"], ["$"]),
           ("pass rate", ["group A", "group B", "group C"], ["%"])],
}  # fmt: skip
CHART_TYPES = {"fr": [("en barres", "bar"), ("en courbe", "line"), ("en camembert", "pie"), ("", None)],
               "en": [("bar", "bar"), ("line", "line"), ("pie", "pie"), ("", None)]}  # fmt: skip


def chart_data(rng, lang):
    metric, labels, units = rng.choice(CHART_SETS[lang])
    labels = labels[: rng.randint(3, len(labels))]
    unit = rng.choice(units)
    lo, hi = rng.choice([(12, 480), (1000, 9000), (40, 160)])
    vals = [rng.randint(lo, hi) for _ in labels]
    if unit == "%":
        vals = [rng.randint(5, 60) for _ in labels]
    return metric, labels, vals, unit


def g_chart(rng, lang):
    metric, labels, vals, unit = chart_data(rng, lang)
    tw, typ = rng.choice(CHART_TYPES[lang])
    if metric == "budget" and typ == "line":
        tw, typ = CHART_TYPES[lang][2]
    sep = rng.choice([", ", " ; ", " / "]) if lang == "fr" else ", "
    colon = " : " if lang == "fr" else ": "

    def show(v):
        if lang == "en" and unit == "$":
            return f"${_num(v, lang)}"
        return f"{_num(v, lang)}" + (f" {unit}" if unit and unit != "%" else unit)

    pairs = sep.join(f"{lab} {show(v)}" if rng.random() < 0.7 else f"{lab}{colon}{show(v)}"
                     for lab, v in zip(labels, vals, strict=True))  # fmt: skip
    if lang == "fr":
        tid, tpl = _pick(rng, [("ch1", "fais un graphique {t} des {m} : {p}"), ("ch2", "graphique {t} de nos {m} : {p}"),
                               ("ch3", "peux-tu tracer nos {m} {t} ? {p}"), ("ch4", "{m} : {p}. Fais-en un graphique {t}")])  # fmt: skip
        title = _cap(metric)
        col = "Libellé"
    else:
        tid, tpl = _pick(rng, [("che1", "make a {t} chart of our {m}: {p}"), ("che2", "chart our {m} ({t}): {p}"),
                               ("che3", "{m}: {p}. Turn it into a {t} chart")])  # fmt: skip
        title = _cap(metric)
        col = "Label"
    text = " ".join(tpl.format(t=tw, m=metric, p=pairs).split()).replace("( )", "").replace("()", "")
    text = text.replace(" ):", "):").replace("( ", "(")
    args = {"title": title, "columns": [col, _cap(metric)], "rows": [[lab, v] for lab, v in zip(labels, vals, strict=True)]}
    if typ:
        args = {"title": title, "type": typ, "columns": args["columns"], "rows": args["rows"]}
    if unit:
        args["unit"] = unit
    return Ask(lang, text, [("make_chart", args)], tid)


SHEETS = {"fr": [("dépenses du mois", ["Poste", "Montant (€)"], ["loyer", "électricité", "internet", "assurance",
                                                                 "courses", "transport"]),
                 ("suivi des ventes", ["Vendeur", "Ventes"], ["Paul", "Claire", "Karim", "Sophie", "Inès"]),
                 ("stock", ["Article", "Quantité"], ["stylos", "cahiers", "classeurs", "agrafes", "enveloppes"])],
          "en": [("monthly expenses", ["Item", "Amount ($)"], ["rent", "electricity", "internet", "insurance",
                                                               "groceries"]),
                 ("sales tracker", ["Rep", "Sales"], ["John", "Anna", "Sarah", "David"])]}  # fmt: skip


def g_sheet(rng, lang):
    title, cols, items = rng.choice(SHEETS[lang])
    items = rng.sample(items, rng.randint(3, len(items)))
    vals = [rng.randint(5, 1200) for _ in items]
    pairs = ", ".join(f"{i} {v}" for i, v in zip(items, vals, strict=True))
    if lang == "fr":
        tid, tpl = _pick(rng, [("sh1", "crée un tableur « {t} » avec : {p}"), ("sh2", "fais-moi un fichier Excel {t} : {p}"),
                               ("sh3", "mets ça dans un tableau Excel ({t}) : {p}")])  # fmt: skip
    else:
        tid, tpl = _pick(rng, [("she1", "create a spreadsheet \"{t}\" with: {p}"), ("she2", "put this in an Excel file ({t}): {p}")])
    args = {"title": _cap(title), "columns": cols, "rows": [[i, v] for i, v in zip(items, vals, strict=True)]}
    return Ask(lang, tpl.format(t=title, p=pairs), [("make_sheet", args)], tid)


def g_search(rng, lang):
    fr = lang == "fr"
    if rng.random() < 0.65:
        subj = rng.choice(B.NEWS_FR if fr else B.NEWS_EN)
        rec = rng.choice(["day", "week", "week", "week", "month"])
        tpls = [("ws1", "quelles sont les dernières nouvelles sur {s} ?"), ("ws2", "cherche sur le web {s}"),
                ("ws3", "où en est {s} ?"), ("ws4", "des infos récentes sur {s} ?"),
                ("ws5", "fais une recherche : {s}")] if fr else \
            [("wse1", "what's the latest on {s}?"), ("wse2", "search the web for {s}"), ("wse3", "any news on {s}?")]  # fmt: skip
        tid, tpl = _pick(rng, tpls)
        q = re.sub(r"^(?:les |le |la |l'|the )", "", subj)
        args = {"query": q, "recency": rec}
        return Ask(lang, tpl.format(s=subj), [("web_search", args)], tid, "news")
    fr_q, en_q = rng.choice(B.SEARCH_TECH)
    if fr:
        tid, tpl = _pick(rng, [("ws10", "cherche comment {q}"), ("ws11", "trouve un tuto pour {q}")])
        q = re.sub(r"^comment ", "", fr_q)
        args = {"query": fr_q if tid == "ws10" else q, "alt_query": en_q}
        return Ask(lang, tpl.format(q=q), [("web_search", args)], tid, "how")
    return Ask(lang, f"search the web: {en_q}", [("web_search", {"query": en_q})], "wse10", "how")


def g_read_page(rng, lang):
    url = rng.choice(B.URLS)
    tpls = [("rp1", "résume cette page : {u}"), ("rp2", "que dit cet article ? {u}"),
            ("rp3", "lis {u} et donne-moi l'essentiel"), ("rp4", "{u}\nTu peux me faire un résumé ?"),
            ("rp5", "qu'est-ce qu'il y a d'important dans {u} ?")] if lang == "fr" else \
        [("rpe1", "summarise this page: {u}"), ("rpe2", "what does this article say? {u}"),
         ("rpe3", "read {u} and give me the key points")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(u=url), [("read_page", {"url": url})], tid)


def g_read_file(rng, lang):
    f = rng.choice(B.FILES if lang == "fr" else B.FILES_EN)
    tpls = [("rf1", "résume {f}"), ("rf2", "qu'est-ce qu'il y a dans {f} ?"), ("rf3", "lis le fichier {f} et liste les points clés"),
            ("rf4", "peux-tu analyser le document joint ?"), ("rf5", "fais-moi la synthèse de {f}")] if lang == "fr" else \
        [("rfe1", "summarise {f}"), ("rfe2", "what's in {f}?"), ("rfe3", "can you go through the attached file?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(f=f), [("read_file", {"path": f})], tid, attach=[f])


def g_recall(rng, lang):
    q = rng.choice(B.RECALL_Q if lang == "fr" else B.RECALL_Q_EN)
    if lang == "fr":
        tid, tpl, kind = rng.choice([("rc1", "retrouve ce qu'on avait dit sur {q}", None),
                                     ("rc2", "tu te souviens de notre échange sur {q} ?", "conversation"),
                                     ("rc3", "on avait parlé de {q}, tu retrouves ?", None),
                                     ("rc4", "retrouve la carte que tu m'avais montrée pour {q}", "result"),
                                     ("rc5", "qu'est-ce que je t'avais demandé sur {q} ?", "conversation")])  # fmt: skip
    else:
        tid, tpl, kind = rng.choice([("rce1", "find what we said about {q}", None),
                                     ("rce2", "do you remember our chat about {q}?", "conversation")])  # fmt: skip
    args = {"query": _strip_article(q)}
    if kind:
        args["kind"] = kind
    return Ask(lang, tpl.format(q=q), [("recall", args)], tid, recall=True)


def g_open_deliverable(rng, lang):
    d = rng.choice(B.DELIVERABLES if lang == "fr" else B.DELIVERABLES_EN)
    tpls = [("od1", "rouvre {d}"), ("od2", "reprends {d}"), ("od3", "tu peux me rouvrir {d} ?"),
            ("od4", "je veux retravailler {d}")] if lang == "fr" else \
        [("ode1", "reopen {d}"), ("ode2", "open {d} again")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    q = re.sub(r"^(?:ma |mon |mes |le |la |l'|the |my )", "", d)
    return Ask(lang, tpl.format(d=d), [("open_deliverable", {"query": q})], tid, recall=True)


def g_memory_lookup(rng, lang):
    if rng.random() < 0.5:
        tpls = [("ml1", "qu'est-ce que tu sais de moi ?"), ("ml2", "que retiens-tu sur moi ?"),
                ("ml3", "montre-moi ce que tu as mémorisé sur moi")] if lang == "fr" else \
            [("mle1", "what do you know about me?"), ("mle2", "what have you remembered about me?")]  # fmt: skip
        tid, text = _pick(rng, tpls)
        return Ask(lang, text, [("memory_lookup", {})], tid, recall=True)
    topic = rng.choice(B.MEMORY_TOPICS) if lang == "fr" else rng.choice(["my job", "my preferences", "my team"])
    text = f"que retiens-tu sur {topic} ?" if lang == "fr" else f"what do you remember about {topic}?"
    return Ask(lang, text, [("memory_lookup", {"query": topic})], "ml10" if lang == "fr" else "mle10", recall=True)


def g_memory_forget(rng, lang):
    f = rng.choice(B.FORGET if lang == "fr" else B.FORGET_EN)
    tpls = [("mf1", "oublie que {f}"), ("mf2", "efface le fait que {f}"), ("mf3", "ne retiens plus que {f}")] \
        if lang == "fr" else [("mfe1", "forget that {f}"), ("mfe2", "please stop remembering that {f}")]
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(f=f), [("memory_forget", {"query": f})], tid, recall=True)


def g_dpe(rng, lang):
    """Energy labels of a French commune or postcode (energy_label, ADEME): an aggregate, never one dwelling."""
    c = rng.choice(B.COMMUNES)
    tpls = [("dp1", "répartition des DPE à {c}"), ("dp2", "combien de passoires thermiques à {c} ?"),
            ("dp3", "étiquettes énergie des logements à {c}"), ("dp4", "part des logements classés F ou G à {c}")] if lang == "fr" else \
        [("dpe1", "energy labels of homes in {c}"), ("dpe2", "share of energy sieves in {c}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c), [("energy_label", {"place": c})], tid)


def g_medicine(rng, lang):
    """The official reference card of a NAMED medicine (find_medicine, the public medicines database); never advice."""
    n = rng.choice(["Doliprane 1000 mg", "Spasfon", "Clamoxyl 1 g", "Dafalgan 500 mg", "Advil 200 mg", "Smecta",
                    "Levothyrox 50 microgrammes", "Kardégic 75 mg", "amoxicilline 1 g", "Gaviscon"])  # fmt: skip
    tpls = [("md1", "le médicament {n} est-il remboursé ?"), ("md2", "substance active du médicament {n}"),
            ("md3", "le médicament {n} est-il sur ordonnance ?"), ("md4", "fiche du médicament {n}")] if lang == "fr" else \
        [("mde1", "is the medicine {n} prescription-only in France?"), ("mde2", "active ingredient of the medicine {n}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(n=n), [("find_medicine", {"name": n})], tid)


def g_fuel(rng, lang):
    """Fuel prices at the stations near a French place (fuel_prices, the official instant feed): today's prices."""
    c = rng.choice(B.COMMUNES)
    key, fr, en = rng.choice([("gazole", "gazole", "diesel"), ("e10", "SP95-E10", "SP95-E10"), ("sp98", "SP98", "SP98"),
                              ("e85", "E85", "E85"), ("sp95", "SP95", "SP95")])  # fmt: skip
    tpls = [("fu1", "où est le {f} le moins cher à {c} ?"), ("fu2", "prix du {f} dans les stations de {c}"),
            ("fu3", "tarif du {f} à la pompe à {c} aujourd'hui"), ("fu4", "stations-service les moins chères à {c} pour le {f}")] if lang == "fr" else \
        [("fue1", "where is {f} cheapest in {c}?"), ("fue2", "{f} prices at the pump in {c}")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c, f=fr if lang == "fr" else en), [("fuel_prices", {"place": c, "fuel": key})], tid)


def g_school(rng, lang):
    """The schools of a French commune (find_school, the Ministry's directory): by kind and sector."""
    c = rng.choice(B.COMMUNES)
    kind, fr, en = rng.choice([("college", "collèges", "middle schools"), ("lycee", "lycées", "high schools"),
                               ("maternelle", "écoles maternelles", "nursery schools"),
                               ("ecole", "écoles primaires", "primary schools")])  # fmt: skip
    tpls = [("sc1", "quels sont les {k} de {c} ?"), ("sc2", "liste des {k} à {c}"), ("sc3", "combien de {k} à {c} ?"),
            ("sc4", "{k} à {c} : noms et adresses")] if lang == "fr" else \
        [("sce1", "list of {k} in {c}"), ("sce2", "how many {k} are there in {c}?")]  # fmt: skip
    tid, tpl = _pick(rng, tpls)
    return Ask(lang, tpl.format(c=c, k=fr if lang == "fr" else en), [("find_school", {"place": c, "kind": kind})], tid)


GENERATORS = {
    "get_weather": g_weather, "find_places": g_places, "route_travel": g_route, "find_company": g_company,
    "convert_currency": g_fx, "work_calendar": g_calendar, "lookup_entity": g_entity, "get_statistics": g_stats,
    "find_tenders": g_tenders, "find_papers": g_papers, "find_commune": g_commune, "get_quote": g_quote,
    "plot_function": g_plot, "check_identifier": g_identifier, "water_quality": g_water, "get_brief": g_brief,
    "air_quality": g_air, "natural_risks": g_risks, "energy_label": g_dpe, "find_medicine": g_medicine,
    "fuel_prices": g_fuel, "find_school": g_school,
    "energy_now": g_energy,
    "find_demarche": g_demarche, "find_recipe": g_recipe,
    "about_bird": g_about, "draw_scene": g_draw, "make_chart": g_chart, "make_sheet": g_sheet,
    "web_search": g_search, "read_page": g_read_page, "read_file": g_read_file, "recall": g_recall,
    "open_deliverable": g_open_deliverable, "memory_lookup": g_memory_lookup, "memory_forget": g_memory_forget,
}  # fmt: skip
# per-tool share of PER_TOOL: the many-phrasing tools get more; the small closed sets less (their unique texts run out)
TOOL_WEIGHT = {"about_bird": 0.25, "memory_lookup": 0.3, "get_brief": 0.6, "water_quality": 0.8, "air_quality": 0.8, "natural_risks": 0.8, "energy_label": 0.6, "find_medicine": 0.6, "fuel_prices": 0.6, "find_school": 0.6, "energy_now": 0.5, "find_commune": 0.9,
               "find_demarche": 0.8, "find_recipe": 0.8,
               "memory_forget": 0.6, "open_deliverable": 0.7, "read_page": 0.8, "lookup_entity": 0.9}  # fmt: skip


# ---------------------------------------------------------------- reasoning traces (in the person's language)

TOOL_WHAT = {
    "get_weather": ("la météo d'une ville", "the weather of a town"),
    "find_places": ("des lieux sur une carte", "places on a map"),
    "route_travel": ("un trajet entre deux lieux", "a route between two places"),
    "find_company": ("une entreprise du registre officiel", "a company in the official register"),
    "convert_currency": ("une conversion de devises au taux BCE", "a currency conversion at the ECB rate"),
    "work_calendar": ("des jours fériés ou ouvrés", "public holidays or working days"),
    "lookup_entity": ("une fiche encyclopédique", "an encyclopaedia card"),
    "get_statistics": ("une série statistique officielle", "an official statistics series"),
    "find_tenders": ("des appels d'offres publics", "public tenders"),
    "find_papers": ("des publications scientifiques", "scholarly works"),
    "find_commune": ("la fiche d'une commune ou une adresse", "a commune card or an address"),
    "get_quote": ("un cours de bourse", "a market price"),
    "plot_function": ("le tracé d'une fonction", "the plot of a function"),
    "check_identifier": ("la vérification d'un identifiant", "checking an identifier"),
    "water_quality": ("la qualité de l'eau du robinet", "tap water quality"),
    "air_quality": ("la qualité de l'air et les pollens d'un lieu", "the air quality and pollens of a place"),
    "natural_risks": ("les risques naturels et technologiques connus d'un lieu en France",
                      "the known natural and technological risks of a place in France"),
    "energy_label": ("la répartition des étiquettes énergie (DPE) d'une commune ou d'un code postal",
                     "the spread of energy labels (DPE) in a French commune or postcode"),
    "find_medicine": ("la fiche officielle de référence d'un médicament nommé", "the official reference card of a named medicine"),
    "fuel_prices": ("les prix des carburants dans les stations proches d'un lieu en France",
                    "fuel prices at the stations near a place in France"),
    "find_school": ("les écoles, collèges et lycées d'une commune française", "the schools of a French commune"),
    "energy_now": ("le mix électrique français en ce moment", "the French electricity mix right now"),
    "find_demarche": ("la fiche officielle d'une démarche administrative", "the official fiche of a procedure"),
    "find_recipe": ("la recette d'un plat, lue sur une page web", "the recipe of a dish, read from a web page"),
    "get_brief": ("le brief du matin", "the morning brief"),
    "about_bird": ("des informations officielles sur Bird", "Bird's official facts"),
    "draw_scene": ("un dessin", "a drawing"),
    "make_chart": ("un graphique de ses propres chiffres", "a chart of their own figures"),
    "edit_chart": ("une modification du graphique affiché", "a change to the chart shown"),
    "make_sheet": ("un tableur avec ses données", "a spreadsheet of their data"),
    "web_search": ("une information récente sur le web", "recent information from the web"),
    "read_page": ("le contenu d'une page web", "the content of a web page"),
    "read_file": ("le contenu de son fichier", "the content of their file"),
    "recall": ("un échange passé", "an earlier exchange"),
    "open_deliverable": ("un livrable déjà fait", "a deliverable made earlier"),
    "memory_lookup": ("ce que je retiens de la personne", "what I remember about the person"),
    "memory_forget": ("l'oubli d'un repère", "forgetting a note"),
}  # fmt: skip


def _argstr(args: dict, lang: str) -> str:
    if not args:
        return "sans argument" if lang == "fr" else "no argument"
    parts = []
    for k, v in args.items():
        if isinstance(v, list):
            v = f"{len(v)} {'lignes' if lang == 'fr' else 'rows'}" if k == "rows" else ", ".join(map(str, v))
        elif isinstance(v, dict):
            v = json.dumps(v, ensure_ascii=False)
        parts.append(f"{k} = « {v} »" if lang == "fr" else f'{k} = "{v}"')
    return ", ".join(parts)


def reason_call(calls: list[tuple[str, dict]], lang: str, rng: random.Random) -> str:
    fr = lang == "fr"
    if len(calls) > 1:
        parts = [f"{n} ({_argstr(a, lang)})" for n, a in calls]
        return rng.choice([
            "Deux demandes indépendantes dans le même message. Je lance les deux appels ensemble : " + " et ".join(parts) + ".",
            "Il y a deux choses à chercher : " + " ; ".join(parts) + ". Aucune ne dépend de l'autre, donc deux appels en parallèle.",
        ] if fr else [
            "Two independent requests in one message. I make both calls at once: " + " and ".join(parts) + ".",
            "Two things to look up: " + "; ".join(parts) + ". Neither depends on the other, so two parallel calls.",
        ])  # fmt: skip
    name, args = calls[0]
    what = TOOL_WHAT[name][0 if fr else 1]
    a = _argstr(args, lang)
    return rng.choice([
        f"La personne demande {what}. L'outil {name} fait exactement ça ; je reprends ses mots : {a}.",
        f"Demande claire : {what}. Je ne réponds pas de mémoire, j'appelle {name} avec {a}.",
        f"{_cap(what)} : c'est le rôle de {name}. Arguments tirés du message : {a}. Un seul appel suffit.",
        f"Il s'agit de {what}. Rien à deviner : {name}, {a}.",
    ] if fr else [
        f"The person wants {what}. {name} does exactly that; I copy their words: {a}.",
        f"Clear request: {what}. I won't answer from memory, I call {name} with {a}.",
        f"{_cap(what)}: that is {name}'s job. Arguments from the message: {a}. One call is enough.",
        f"This is about {what}. Nothing to guess: {name}, {a}.",
    ])  # fmt: skip


# ---------------------------------------------------------------- tool results computed by the harness's own code

SKY_CODES = ["clearsky_day", "fair_day", "partlycloudy_day", "cloudy", "fog", "lightrain", "rain", "heavyrain",
             "rainshowers_day", "lightrainshowers_day"]  # fmt: skip
COLD_CODES = ["lightsnow", "snow", "sleet"]  # only when the day stays near freezing
WET = {"lightrain", "rain", "heavyrain", "rainshowers_day", "lightsnow", "snow", "sleet", "lightrainshowers_day"}
TROPICAL = {"Abidjan", "Dakar", "Singapour", "Singapore", "Bangkok", "Mexico", "Mexico City", "Fort-de-France",
            "Pointe-à-Pitre", "Saint-Denis de La Réunion"}
SOUTH = {"Sydney", "Melbourne", "Buenos Aires", "Cape Town"}
MILD = {"Marseille", "Nice", "Montpellier", "Toulon", "Cannes", "Antibes", "Ajaccio", "Bastia", "Perpignan", "Nîmes",
        "Arles", "Avignon", "Aix-en-Provence", "Sète", "Béziers", "Narbonne", "Barcelone", "Barcelona", "Lisbonne",
        "Lisbon", "Rome", "Madrid", "Athènes", "Athens", "Casablanca", "Tunis", "Marrakech", "Marrakesh", "Biarritz",
        "Bayonne", "Menton", "San Francisco", "Porto", "Istanbul"}
MOUNTAIN = {"Chamonix", "Briançon", "Gap", "Annecy", "Chambéry", "Grenoble"}


def climate_low(place: str, d: date) -> int:
    """A plausible daily low for the place and the month (northern seasons flipped in the south)."""
    month = d.month if place not in SOUTH else (d.month + 6 - 1) % 12 + 1
    season = [-1, 0, 3, 6, 9, 13, 15, 15, 12, 8, 4, 1][month - 1]  # a temperate low, January to December
    if place in TROPICAL:
        return 22 + (season > 8)
    return season + (5 if place in MILD else -5 if place in MOUNTAIN else 0)


def weather_result(place: str, day_word: str | None, lang: str, now: datetime, rng: random.Random) -> tuple[str, dict]:
    """(the text ``weather._text`` gives the model, the summary) for a synthetic forecast: the real format, made-up
    weather (the record is marked ``synthetic_result``: a forecast, never a fact)."""
    from birds.harness.tools import weather as W

    today = now.date()
    d = (W.resolve_day(day_word, today, lang) if day_word else today) or today

    def tile(dd: date) -> dict:
        lo = climate_low(place, dd) + rng.randint(-3, 3)
        code = rng.choice(SKY_CODES + (COLD_CODES if lo <= 0 else []))
        rain = round(rng.uniform(0.2, 12), 1) if code in WET else 0
        return {"d": dd.isoformat(), "min": lo, "max": lo + (rng.randint(1, 3) if code in COLD_CODES else
                                                              rng.randint(4, 10)), "icon": W.sky(code)["icon"],
                "label": W.sky(code)[lang], "rain": rain, "prob": rng.randrange(40, 100, 5) if rain else 0,
                "wind": rng.randint(5, 50)}  # fmt: skip

    tiles = [tile(today + timedelta(days=i)) for i in range(7)]
    t = next((x for x in tiles if x["d"] == d.isoformat()), tiles[0])
    kind = "now" if d == today else "day"
    summary = {"kind": kind, "temp": round(rng.uniform(t["min"], t["max"]), 1) if kind == "now" else t["max"],
               "icon": t["icon"], "label": t["label"], "wind_kmh": t["wind"], "rain_mm": t["rain"],
               "rain_prob": t["prob"] if t["rain"] else None, "min": t["min"], "max": t["max"]}  # fmt: skip
    region = rng.choice(["France", "France", ""]) if place in B.TOWNS_FR else ""
    w = {"place": {"name": place, "region": region}, "tz": "Europe/Paris", "day": d.isoformat(), "summary": summary,
         "days": tiles}  # fmt: skip
    return W._text(w, lang, 1), summary


UMBRELLA_TIDS = {"wx3", "wx4", "wxe2", "wxe5"}
COAT_TIDS = {"wx15", "wxe10"}  # « faut-il un manteau ? » only: a temperature question gets no unasked « oui »
SNOW_TIDS = {"wx8", "wxe6"}
WIND_TIDS = {"wx9", "wxe9"}


def weather_answer(place: str, day: str | None, lang: str, s: dict, rng: random.Random, tid: str = "") -> str:
    fr = lang == "fr"
    if s["kind"] == "now":
        if day:
            lead = f"{_cap(day)} à {place}" if fr else f"{_cap(day)} in {place}"
        else:
            lead = f"En ce moment à {place}" if fr else f"Right now in {place}"
        temp = f"{_num(s['temp'], lang)} °C" + (" en ce moment" if fr and day else " now" if day else "")
        first = (f"{lead} : {s['label'].lower()}, {temp}, entre {s['min']} et {s['max']} °C sur la journée"
                 if fr else f"{lead}: {s['label'].lower()}, {temp}, {s['min']} to {s['max']} °C over the day")
    else:
        dw = _cap(day) if fr else _cap(day if day.startswith(("this", "next", "to")) else "on " + day)
        first = (f"{dw} à {place} : {s['label'].lower()}, entre {s['min']} et {s['max']} °C" if fr else
                 f"{dw} in {place}: {s['label'].lower()}, {s['min']} to {s['max']} °C")
    snow = bool(re.search(r"neige|snow", s["label"], re.I))
    if s["rain_mm"]:
        rain = _num(s["rain_mm"], lang)
        if snow:
            first += f", avec {rain} mm de précipitations attendus" if fr else f", with {rain} mm of precipitation expected"
        else:
            first += f", avec {rain} mm de pluie attendus" if fr else f", with {rain} mm of rain expected"
    else:
        first += ", sans pluie prévue" if fr else ", no rain expected"
    first += " [1]."
    tips = []
    if s["rain_mm"] and s["rain_mm"] >= 1:
        tips.append(rng.choice(["Prends un parapluie.", "Un parapluie ne sera pas de trop."]) if fr else
                    rng.choice(["Take an umbrella.", "An umbrella would be wise."]))  # fmt: skip
    if s["max"] <= 4:
        tips.append("Couvre-toi bien, il fera froid." if fr else "Wrap up warm, it will be cold.")
    if s["wind_kmh"] >= 40:
        tips.append(f"Attention au vent, jusqu'à {s['wind_kmh']} km/h." if fr else f"Mind the wind, up to {s['wind_kmh']} km/h.")
    if not tips and s["icon"] in ("sun", "partly_day"):
        tips.append("Une bonne journée pour sortir." if fr else "A good day to be outside.")
    if not tips:
        tips.append("Le détail heure par heure est dans la carte." if fr else "The hour-by-hour detail is in the card.")
    tip = rng.choice(tips + [""])
    if tid in UMBRELLA_TIDS:  # the question asked gets its answer first
        yes = bool(s["rain_mm"] and s["rain_mm"] >= 1)
        tip = (("Oui, prends un parapluie." if yes else "A priori pas besoin de parapluie.") if fr else
               ("Yes, take an umbrella." if yes else "No umbrella needed, by the look of it."))  # fmt: skip
    elif tid in SNOW_TIDS:
        tip = (("Oui, de la neige est prévue." if snow else "Pas de neige prévue.") if fr else
               ("Yes, snow is forecast." if snow else "No snow in the forecast."))  # fmt: skip
    elif tid in WIND_TIDS:
        windy = s["wind_kmh"] >= 30
        tip = ((f"Oui, du vent jusqu'à {s['wind_kmh']} km/h." if windy else f"Peu de vent : {s['wind_kmh']} km/h.") if fr
               else (f"Yes, wind up to {s['wind_kmh']} km/h." if windy else f"Little wind: {s['wind_kmh']} km/h."))
    elif tid in COAT_TIDS:
        cold = s["max"] <= 12
        tip = (("Oui, un manteau sera utile." if cold else "Une veste légère suffira.") if fr else
               ("Yes, a coat will help." if cold else "A light jacket will do."))  # fmt: skip
    return (first + (" " + tip if tip else "")).strip()


@contextmanager
def _ecb(rates: dict[str, float], day: str):
    """The ECB file ``fx.convert_currency`` reads, served from synthetic reference rates (no network)."""
    from birds.harness.tools import fx

    cubes = "".join(f"<Cube currency='{c}' rate='{r}'/>" for c, r in rates.items())
    xml = f"<Envelope><Cube><Cube time='{day}'>{cubes}</Cube></Cube></Envelope>"
    saved = fx.geo.get_json
    fx.geo.get_json = lambda *a, **k: xml
    try:
        yield fx
    finally:
        fx.geo.get_json = saved


def fx_result(args: dict, lang: str, now: datetime, rng: random.Random) -> str:
    rates = {c: round(r * rng.uniform(0.97, 1.03), 4) for c, r in B.ECB_RATES.items()}
    back = 1 if now.weekday() < 5 else now.weekday() - 3
    day = (now.date() - timedelta(days=back)).isoformat()
    ctx = SimpleNamespace(lang=lang, config=SimpleNamespace(fx_url="https://ecb.invalid/eurofxref-daily.xml"),
                          sources=[], step_info=None)  # fmt: skip
    with _ecb(rates, day) as fx:
        return fx.convert_currency(args, ctx)


_FX_LINE = re.compile(r"^(?P<a>[\d  ,.]+ [A-Z]{3}) = (?P<b>[\d  ,.]+ [A-Z]{3}) \(.*?(?P<date>\d{4}-\d{2}-\d{2})")


def fx_answer(lang: str, result: str, rng: random.Random) -> str:
    m = _FX_LINE.search(result)
    a, b, d = m["a"], m["b"], m["date"]
    y, mo, da = (int(x) for x in d.split("-"))
    dw = f"{da} {_MONTHS['fr'][mo - 1]} {y}" if lang == "fr" else f"{_MONTHS['en'][mo - 1]} {da}, {y}"
    return rng.choice([
        f"{a} = {b}, au taux de référence de la BCE du {dw} [1].",
        f"Au taux de référence BCE du {dw}, {a} font {b} [1]. C'est un taux indicatif, pas celui de ta banque.",
        f"Ça fait {b} pour {a} (taux de référence BCE du {dw}) [1].",
    ] if lang == "fr" else [
        f"{a} = {b} at the ECB reference rate of {dw} [1].",
        f"At the ECB reference rate of {dw}, {a} is {b} [1]. A reference rate, not your bank's rate.",
        f"That's {b} for {a} (ECB reference rate, {dw}) [1].",
    ])  # fmt: skip


def result_and_answer(name: str, args: dict, lang: str, now: datetime, rng: random.Random,
                      tid: str = "") -> tuple[str, str] | None:
    """(tool result, grounded answer) for the tools whose result the harness's own code can produce offline."""
    if name == "get_weather":
        result, s = weather_result(args["place"], args.get("day"), lang, now, rng)
        return result, weather_answer(args["place"], args.get("day"), lang, s, rng, tid)
    if name == "convert_currency":
        result = fx_result(args, lang, now, rng)
        return result, fx_answer(lang, result, rng)
    return None


# ---------------------------------------------------------------- records


def _now(rng: random.Random) -> datetime:
    """A day in the season the model will serve (December 2026 to autumn 2027), at a working hour."""
    return datetime(2026, 12, 1, 9, 0) + timedelta(days=rng.randrange(0, 300), hours=rng.randrange(0, 10))


def record(sub: str, lang: str, msgs: list[dict], tools: list[dict], thinking: bool, tid: str,
           loss_last: bool = False, **meta) -> dict:
    users = "|".join(fold(m["content"]) for m in msgs if m["role"] == "user")
    calls = [c["function"]["name"] for m in msgs if m["role"] == "assistant" for c in m.get("tool_calls") or []]
    rec = {"id": "tv2-" + sub + "-" + hashlib.blake2b(f"{sub}|{users}|{calls}".encode(), digest_size=6).hexdigest(),
           "source": SOURCE, "license": LICENSE, "lang": lang, "task": f"tools_{sub}", "thinking": thinking,
           "tools": tools, "messages": msgs, "meta": {"sub": sub, "tid": tid, "calls": calls, **meta}}  # fmt: skip
    if loss_last:
        rec["loss"] = "last"
    return rec


def user_content(ask: Ask, rng: random.Random, typed: bool = True) -> str:
    keep = " ".join(json.dumps(a, ensure_ascii=False) for _n, a in ask.calls)
    text = surface(ask.text, ask.lang, rng, keep) if typed else ask.text
    for f in ask.attach:
        text += "\n\n" + attach_note(ask.lang, f)
    return text


def _assistant_calls(calls: list[tuple[str, dict]], lang: str, think: bool, rng: random.Random) -> dict:
    m = {"role": "assistant", "content": "", "tool_calls": [call(n, copy.deepcopy(a)) for n, a in calls]}
    if think:
        m["reasoning_content"] = reason_call(calls, lang, rng)
    return m


def call_record(ask: Ask, rng: random.Random) -> dict:
    """One request, its exact call(s); ends on the call (the label)."""
    now, think = _now(rng), rng.random() < THINK_SHARE
    tools = offered({n for n, _ in ask.calls}, rng, recall=ask.recall)
    msgs = [{"role": "system", "content": system_prompt(ask.lang, now, rng)},
            {"role": "user", "content": user_content(ask, rng)}, _assistant_calls(ask.calls, ask.lang, think, rng)]
    return record("call" if len(ask.calls) == 1 else "parallel", ask.lang, msgs, tools, think, ask.tid, sub_kind=ask.sub)


def loop_record(ask: Ask, rng: random.Random) -> dict | None:
    """call → the harness's result text → the grounded answer."""
    name, args = ask.calls[0]
    now = _now(rng)
    got = result_and_answer(name, args, ask.lang, now, rng, ask.tid)
    if got is None:
        return None
    result, answer = got
    think = rng.random() < THINK_SHARE
    final = {"role": "assistant", "content": answer}
    if think:
        final["reasoning_content"] = rng.choice(
            ["Le résultat est là ; l'essentiel en une ou deux phrases, la source citée [1].",
             "J'ai les chiffres de l'outil : je les reprends tels quels, sans en ajouter."] if ask.lang == "fr" else
            ["The result is in; the gist in one or two sentences, source cited [1].",
             "I have the tool's figures: I repeat them as they are, adding none."])  # fmt: skip
    msgs = [{"role": "system", "content": system_prompt(ask.lang, now, rng)},
            {"role": "user", "content": user_content(ask, rng)}, _assistant_calls(ask.calls, ask.lang, think, rng),
            {"role": "tool", "content": result}, final]  # fmt: skip
    return record("loop", ask.lang, msgs, offered({name}, rng), think, ask.tid, synthetic_result=True)


# ---------------------------------------------------------------- follow-ups (earlier turn as the server renders it)

NEUTRAL = {"fr": ["Voilà, c'est affiché dans la carte.", "C'est dans la carte ci-dessous.",
                  "Voici ce que j'ai trouvé, détaillé dans la carte."],
           "en": ["Here it is, shown in the card.", "It's in the card below.", "Here is what I found, in the card."]}  # fmt: skip
SOURCES = {"get_weather": ("MET Norway", "https://api.met.no/weatherapi/locationforecast/2.0/documentation"),
           "convert_currency": ("BCE — taux de référence", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/"
                                "euro_reference_exchange_rates/html/index.en.html")}  # fmt: skip


def earlier_turn(ask: Ask, now: datetime, rng: random.Random, chart: dict | None = None) -> list[dict]:
    """[user, assistant] of the previous turn: the answer then its memo, as ``history._render`` sends them (the
    tool calls and results of a past turn are not in the history: ``agent.compact``)."""
    from birds.harness import history

    name, args = ask.calls[0]
    got = result_and_answer(name, args, ask.lang, now, rng, ask.tid)
    answer = got[1] if got else rng.choice(NEUTRAL[ask.lang])
    if chart:
        answer = rng.choice(["Voici le graphique." if ask.lang == "fr" else "Here is the chart.",
                             "Le graphique est affiché." if ask.lang == "fr" else "The chart is shown."])  # fmt: skip
    src = [{"n": 1, "title": SOURCES[name][0], "url": SOURCES[name][1]}] if name in SOURCES else []
    memo = history.memo(ask.lang, [{"tool": name, "arguments": args}], src, [], None,
                        charts=[chart] if chart else None, context={"tool": name, "args": args})
    content = (answer + "\n\n" + history._memo_text(memo)).strip()
    return [{"role": "user", "content": user_content(ask, rng)}, {"role": "assistant", "content": content}]


def _other(rng, pool, *not_these):
    return rng.choice([x for x in pool if x not in not_these])


def fu_weather(rng, lang):
    a = g_weather(rng, lang)
    prev = a.calls[0][1]
    towns = B.TOWNS_FR if lang == "fr" else B.TOWNS_EN
    if rng.random() < 0.55:
        t = _other(rng, towns, prev["place"])
        tpl = rng.choice(["et à {t} ?", "et pour {t} ?", "même chose pour {t}", "et à {t}, il fera quel temps ?",
                          "{t} aussi stp", "et du côté de {t} ?"] if lang == "fr" else
                         ["what about {t}?", "and {t}?", "same for {t}", "and in {t}?", "how about {t}?"])  # fmt: skip
        new = {**prev, "place": t}
        return a, tpl.format(t=t), [("get_weather", new)]
    days = [d for d in (B.DAYS_FR if lang == "fr" else B.DAYS_EN) if d not in ("aujourd'hui", "today")]
    d = _other(rng, days, prev.get("day"), "on " + str(prev.get("day")))
    tpl = rng.choice(["et {d} ?", "et pour {d} ?", "et {d}, ça donne quoi ?", "{d} plutôt"] if lang == "fr" else
                     ["and {d}?", "what about {d}?", "{d} instead?"])  # fmt: skip
    return a, tpl.format(d=d), [("get_weather", {**prev, "day": re.sub(r"^on ", "", d)})]


def fu_fx(rng, lang):
    a = g_fx(rng, lang)
    prev = a.calls[0][1]
    if rng.random() < 0.6 or "amount" not in prev:
        c = rng.choice([x for x in B.CURRENCIES if x[2] not in (prev["from"], prev["to"])])
        tpl = rng.choice(["et en {c} ?", "et en {c}, ça fait combien ?", "même montant en {c}", "en {c} maintenant"]
                         if lang == "fr" else ["and in {c}?", "what about {c}?", "same amount in {c}"])  # fmt: skip
        return a, tpl.format(c=c[0] if lang == "fr" else c[1]), [("convert_currency", {**prev, "to": c[2]})]
    t, v = _other(rng, B.AMOUNTS if lang == "fr" else B.AMOUNTS_EN, *[x for x in B.AMOUNTS if x[1] == prev["amount"]])
    tpl = rng.choice(["et pour {a} ?", "et {a} ?", "refais avec {a}"] if lang == "fr" else ["and for {a}?", "what about {a}?"])
    return a, tpl.format(a=t), [("convert_currency", {**prev, "amount": v})]


def fu_places(rng, lang):
    while True:
        a = g_places(rng, lang)
        if a.sub == "kind" and "near" in a.calls[0][1]:
            break
    prev = a.calls[0][1]
    if lang == "fr" and rng.random() < 0.5:
        kind = rng.choice([k for k in B.KINDS if k[1] != prev["query"] and k[0] != prev["query"]
                           and k[0] not in ("dentiste", "parc")])
        tpl = rng.choice(["et des {p} ?", "il y a aussi des {p} ?", "et les {p} autour ?"])
        return a, tpl.format(p=kind[1]), [("find_places", {**prev, "query": kind[1]})]
    t = _other(rng, B.TOWNS_FR if lang == "fr" else B.TOWNS_EN, prev.get("near"))
    tpl = rng.choice(["et à {t} ?", "et du côté de {t} ?", "pareil à {t}"] if lang == "fr" else ["and in {t}?", "same in {t}"])
    return a, tpl.format(t=t), [("find_places", {**prev, "near": t})]


def fu_company(rng, lang):
    while True:
        a = g_company(rng, lang)
        if a.calls[0][1]["name"] in B.COMPANIES:
            break
    c = _other(rng, B.COMPANIES, a.calls[0][1]["name"])
    tpl = rng.choice(["et {c} ?", "et l'entreprise {c} ?", "fais pareil pour {c}"] if lang == "fr" else
                     ["and {c}?", "same for {c}"])  # fmt: skip
    return a, tpl.format(c=c), [("find_company", {"name": c})]


def fu_quote(rng, lang):
    while True:
        a = g_quote(rng, lang)
        if "," not in a.calls[0][1]["symbols"]:
            break
    prev = a.calls[0][1]
    if rng.random() < 0.5:
        fr_w, en_w, code = _other(rng, B.QUOTE_RANGES, *[r for r in B.QUOTE_RANGES if r[2] == prev.get("range")])
        tpl = rng.choice(["et {r} ?", "montre-moi {r}", "{r} plutôt"] if lang == "fr" else ["and {r}?", "{r} instead"])
        return a, tpl.format(r=fr_w if lang == "fr" else en_w), [("get_quote", {**prev, "range": code})]
    s2 = _other(rng, B.QUOTES, prev["symbols"])
    tpl = rng.choice(["compare avec {s}", "ajoute {s} pour comparer", "et face à {s} ?"] if lang == "fr" else
                     ["compare with {s}", "add {s} to compare"])  # fmt: skip
    return a, tpl.format(s=s2), [("get_quote", {**prev, "symbols": f"{prev['symbols']}, {s2}"})]


def fu_stats(rng, lang):
    while True:
        a = g_stats(rng, lang)
        if "," not in a.calls[0][1].get("places", "France"):
            break
    prev = a.calls[0][1]
    pool = B.COUNTRIES_FR if lang == "fr" else B.COUNTRIES_EN
    c = _other(rng, pool, prev.get("places", "France"))
    if rng.random() < 0.5:
        tpl = rng.choice(["et pour : {c} ?", "même courbe pour : {c}"] if lang == "fr" else ["and for {c}?", "same for {c}"])
        return a, tpl.format(c=c), [("get_statistics", {**prev, "places": c})]
    tpl = rng.choice(["ajoute : {c}", "compare avec : {c}"] if lang == "fr" else ["add {c}", "compare with {c}"])
    return a, tpl.format(c=c), [("get_statistics", {**prev, "places": f"{prev.get('places', 'France')}, {c}"})]


def fu_route(rng, lang):
    a = g_route(rng, lang)
    prev = a.calls[0][1]
    modes = [("à pied", "pedestrian"), ("à vélo", "bike"), ("en voiture", "car")] if lang == "fr" else \
        [("on foot", "pedestrian"), ("by bike", "bike"), ("by car", "car")]
    w, m = rng.choice([x for x in modes if x[1] != prev.get("mode", "car")])
    tpl = rng.choice(["et {m} ?", "{m}, ça prend combien ?", "et {m}, c'est long ?"] if lang == "fr" else
                     ["and {m}?", "how long {m}?"])  # fmt: skip
    return a, tpl.format(m=w), [("route_travel", {**prev, "mode": m})]


def fu_plot(rng, lang):
    while True:
        a = g_plot(rng, lang)
        prev = a.calls[0][1]
        if not prev["expr"].startswith("r =") and "derivative" not in prev:
            break
    if rng.random() < 0.5:
        tpl = rng.choice(["ajoute la dérivée", "avec sa dérivée stp", "trace aussi la dérivée"] if lang == "fr" else
                         ["add the derivative", "show its derivative too"])  # fmt: skip
        return a, tpl, [("plot_function", {**prev, "derivative": "yes"})]
    lo, hi = rng.choice([("-1", "1"), ("0", "5"), ("-4", "4"), ("2", "8"), ("-10", "0")])
    tpl = rng.choice(["entre {a} et {b} plutôt", "zoome entre {a} et {b}"] if lang == "fr" else
                     ["between {a} and {b} instead", "zoom in from {a} to {b}"])  # fmt: skip
    return a, tpl.format(a=lo, b=hi), [("plot_function", {**prev, "range": f"{lo}:{hi}"})]


DRAW_CHANGES = {"fr": ["ajoute un grand soleil jaune", "mets un arc-en-ciel derrière", "ajoute des fleurs autour",
                       "fais-le de nuit avec des étoiles", "ajoute un deuxième personnage", "rends-le plus coloré",
                       "mets de la neige partout", "ajoute une petite maison au fond", "enlève le soleil",
                       "mets un ciel orange de coucher de soleil"],
                "en": ["add a big yellow sun", "put a rainbow behind it", "add some flowers around",
                       "make it night with stars", "add snow everywhere", "make it more colourful"]}  # fmt: skip


def fu_draw(rng, lang):
    a = g_draw(rng, lang)
    change = rng.choice(DRAW_CHANGES[lang])
    return a, change, [("draw_scene", {"subject": change, "edit": "change"})]


def fu_entity(rng, lang):
    a = g_entity(rng, lang)
    e = _other(rng, B.ENTITIES if lang == "fr" else B.ENTITIES_EN, a.text)
    tpl = rng.choice(["et {e} ?", "fais pareil pour {e}"] if lang == "fr" else ["and {e}?", "same for {e}"])
    return a, tpl.format(e=e), [("lookup_entity", {"name": _strip_article(e)})]


def fu_water(rng, lang):
    a = g_water(rng, lang)
    c = _other(rng, B.COMMUNES, a.calls[0][1]["commune"])
    tpl = rng.choice(["et à {c} ?", "même question pour {c}"] if lang == "fr" else ["and in {c}?", "same for {c}"])
    return a, tpl.format(c=c), [("water_quality", {"commune": c})]


def fu_demarche(rng, lang):
    """The same procedure for another situation (the card's other tab, a new version), or another procedure."""
    fr = lang == "fr"
    a = g_demarche(rng, lang)
    q = a.calls[0][1]["query"]
    if rng.random() < 0.6:
        said, sit = _other_pair(rng, B.DEMARCHE_SIT_FR if fr else B.DEMARCHE_SIT_EN, a.calls[0][1].get("situation"))
        tpl = rng.choice(["et si {s} ?", "{s}, ça change quoi ?"] if fr else ["and if {s}?", "what if {s}?"])
        return a, tpl.format(s=said[:1].lower() + said[1:] if fr else said), [("find_demarche", {"query": q, "situation": sit})]
    need, query = _other_pair(rng, B.DEMARCHE_FR if fr else B.DEMARCHE_EN, q)
    tpl = rng.choice(["et pour {n} ?", "même chose pour {n}"] if fr else ["and to {n}?", "same for: {n}"])
    return a, tpl.format(n=need), [("find_demarche", {"query": query})]


def fu_recipe(rng, lang):
    """The same recipe for another number of people (the card again, rescaled), or another dish."""
    fr = lang == "fr"
    a = g_recipe(rng, lang)
    prev = a.calls[0][1]
    if rng.random() < 0.55:
        n = _other(rng, B.RECIPE_SERVINGS, prev.get("servings"))
        tpl = rng.choice(["et pour {n} personnes ?", "on sera {n}, tu peux adapter ?"] if fr
                         else ["and for {n} people?", "we'll be {n}, can you adapt it?"])  # fmt: skip
        return a, tpl.format(n=n), [("find_recipe", {"query": prev["query"], "servings": n})]
    if fr:
        d, art = _other(rng, B.RECIPE_FR, *[x for x in B.RECIPE_FR if x[0] == prev["query"]])
        return a, rng.choice(["et {a} ?", "même chose pour {a}"]).format(a=art), [("find_recipe", {"query": d})]
    d = _other(rng, B.RECIPE_EN, prev["query"])
    return a, rng.choice(["and {d}?", "same for {d}"]).format(d=d), [("find_recipe", {"query": d})]


def _other_pair(rng, pool, not_this):
    return rng.choice([p for p in pool if p[1] != not_this])


COLORS = {"fr": ["bleu", "vert", "orange", "rouge", "violet", "jaune", "gris"],
          "en": ["blue", "green", "orange", "red", "purple", "yellow", "grey"]}  # fmt: skip


def fu_chart(rng, lang):
    """make_chart then an edit of that chart (edit_chart): only what changes."""
    a = g_chart(rng, lang)
    args = a.calls[0][1]
    chart = {"title": args["title"], "type": args.get("type", "bar"), "columns": args["columns"],
             "rows": args["rows"], "unit": args.get("unit", "")}  # fmt: skip
    labels = [r[0] for r in args["rows"]]
    lab = rng.choice(labels)
    fr = lang == "fr"
    col = rng.choice(COLORS[lang])
    n = rng.randint(10, 500)
    kind = rng.choice(["color", "all", "sort", "type", "horizontal", "set", "remove", "rename", "title"])
    if kind in ("horizontal", "sort") and chart["type"] != "bar":
        kind = "type"
    if kind == "color":
        text, e = (rng.choice([f"mets {lab} en {col}", f"{lab} en {col} stp", f"colore {lab} en {col}"]) if fr else
                   rng.choice([f"make {lab} {col}", f"colour {lab} in {col}"])), {"colors": {lab: col}}  # fmt: skip
    elif kind == "all":
        what = ("toutes les parts" if fr else "all the slices") if chart["type"] == "pie" else \
            ("toutes les barres" if fr else "all the bars") if chart["type"] == "bar" else ("tout" if fr else "everything")
        text, e = (f"{what} en {col}" if fr else f"make {what} {col}"), {"colors": {"all": col}}
    elif kind == "sort":
        desc = rng.random() < 0.6
        text = ((rng.choice(["trie du plus grand au plus petit", "classe par ordre décroissant"]) if desc else
                 "trie par ordre croissant") if fr else
                ("sort from largest to smallest" if desc else "sort in ascending order"))  # fmt: skip
        e = {"sort": "desc" if desc else "asc"}
    elif kind == "type":
        tw, t = rng.choice([x for x in [("en courbe", "line"), ("en camembert", "pie"), ("en barres", "bar")]
                            if x[1] != chart["type"]] if fr else
                           [x for x in [("as a line", "line"), ("as a pie", "pie"), ("as bars", "bar")]
                            if x[1] != chart["type"]])  # fmt: skip
        text, e = (rng.choice([f"{tw} plutôt", f"refais-le {tw}", f"passe-le {tw}"]) if fr else
                   rng.choice([f"{tw} instead", f"redo it {tw}"])), {"type": t}  # fmt: skip
    elif kind == "horizontal":
        text, e = ("en barres horizontales stp" if fr else "horizontal bars please"), {"horizontal": True}
    elif kind == "set":
        text, e = (rng.choice([f"corrige {lab} : {n}", f"en fait {lab} c'est {n}"]) if fr else
                   rng.choice([f"fix {lab}: {n}", f"actually {lab} is {n}"])), {"set": {lab: n}}  # fmt: skip
    elif kind == "remove":
        text, e = (rng.choice([f"enlève {lab}", f"retire {lab} du graphique"]) if fr else f"remove {lab}"), {"remove": [lab]}
    elif kind == "rename":
        new = (f"{lab} (définitif)" if fr else f"{lab} (final)")
        text, e = (f"renomme {lab} en « {new} »" if fr else f'rename {lab} to "{new}"'), {"rename": {lab: new}}
    else:
        t = rng.choice(["Bilan annuel", "Point d'étape", "Résultats"] if fr else ["Annual review", "Results"])
        text, e = (f"change le titre en « {t} »" if fr else f'change the title to "{t}"'), {"title": t}
    return a, text, [("edit_chart", e)], chart


FOLLOWUPS = {"get_weather": fu_weather, "convert_currency": fu_fx, "find_places": fu_places, "find_company": fu_company,
             "get_quote": fu_quote, "get_statistics": fu_stats, "route_travel": fu_route, "plot_function": fu_plot,
             "draw_scene": fu_draw, "lookup_entity": fu_entity, "water_quality": fu_water, "edit_chart": fu_chart,
             "find_demarche": fu_demarche, "find_recipe": fu_recipe}  # fmt: skip
FU_WEIGHT = {"get_weather": 3, "convert_currency": 2, "find_places": 2, "edit_chart": 3, "get_quote": 1.5,
             "get_statistics": 1, "find_company": 1, "route_travel": 1, "plot_function": 1, "draw_scene": 1.5,
             "lookup_entity": 0.7, "water_quality": 0.5, "find_demarche": 0.5, "find_recipe": 0.5}  # fmt: skip
ACKS = {"fr": ["top, merci beaucoup", "génial, c'est parfait", "nickel merci pour l'info", "super, je note",
               "parfait, ça me va", "impeccable", "très bien, merci Bird", "cool merci", "ah super, merci !",
               "ça marche, merci", "génial merci !", "top", "excellent, merci", "c'est exactement ce qu'il me fallait",
               "merci beaucoup Bird", "ok ça marche", "bien reçu", "parfait merci bien", "super utile, merci"],
        "en": ["great, thanks a lot", "perfect, that's what I needed", "cool, thank you", "awesome thanks",
               "nice, cheers", "that works, thanks", "brilliant, thank you", "noted, thanks"]}  # fmt: skip
ACK_REPLIES = {"fr": ["Avec plaisir !", "Je t'en prie.", "Avec plaisir, bonne journée !",
                      "De rien. Si tu as besoin d'autre chose, je suis là.", "Avec plaisir. Bonne continuation !"],
               "en": ["You're welcome!", "Glad it helps.", "Any time. Let me know if you need anything else.",
                      "My pleasure!"]}  # fmt: skip


def followup_record(tool: str, rng: random.Random) -> dict | None:
    """One follow-up record; a draw whose user turn copies an evaluation item (short follow-ups such as « et pour
    8 personnes ? » also live in the fixed batteries) is drawn again, so the gate never has to drop it."""
    from birds.synth import contam_gate

    for _ in range(8):
        rec = _followup_once(tool, rng)
        if rec is None or not contam_gate.record_hit(rec):
            return rec
    return None


def _followup_once(tool: str, rng: random.Random) -> dict | None:
    lang = "en" if rng.random() < EN_SHARE else "fr"
    got = FOLLOWUPS[tool](rng, lang)
    first, text, calls = got[:3]
    chart = got[3] if len(got) > 3 else None
    now = _now(rng)
    think = rng.random() < THINK_SHARE
    hist = earlier_turn(first, now, rng, chart)
    names = {n for n, _ in calls} | {first.calls[0][0]}
    nxt = Ask(lang, text, calls, "fu_" + tool)
    m = _assistant_calls(calls, lang, False, rng)
    if think:
        pname, pargs = first.calls[0]
        nname, nargs = calls[0]
        changed = {k: v for k, v in nargs.items() if pargs.get(k) != v} if nname == pname else nargs
        m["reasoning_content"] = rng.choice([
            f"Le tour précédent utilisait {pname}. « {text} » ne change que {_argstr(changed, lang)} : je relance "
            f"{nname} avec le reste inchangé.",
            f"Suite directe de la demande d'avant ({pname}). Nouvel appel {nname} : {_argstr(nargs, lang)}.",
        ] if lang == "fr" else [
            f"The previous turn used {pname}. \"{text}\" only changes {_argstr(changed, lang)}: I call {nname} again, "
            f"the rest unchanged.",
            f"A direct follow-up to the previous request ({pname}). New call {nname}: {_argstr(nargs, lang)}.",
        ])  # fmt: skip
    msgs = [{"role": "system", "content": system_prompt(lang, now, rng)}, *hist,
            {"role": "user", "content": user_content(nxt, rng)}, m]  # fmt: skip
    return record("followup", lang, msgs, offered(names, rng), think, nxt.tid, loss_last=True, prev=first.calls[0][0])


def ack_record(rng: random.Random) -> dict:
    """A thanks after a card: no call, a short reply (live 02/12: « ok » → the weather again)."""
    lang = "en" if rng.random() < EN_SHARE else "fr"
    tool = rng.choice(["get_weather", "convert_currency", "find_places", "find_company", "get_quote", "lookup_entity",
                       "route_travel", "water_quality", "work_calendar", "get_statistics"])
    first = GENERATORS[tool](rng, lang)
    now = _now(rng)
    think = rng.random() < THINK_SHARE
    text = rng.choice(ACKS[lang])
    reply = {"role": "assistant", "content": rng.choice(ACK_REPLIES[lang])}
    if think:
        reply["reasoning_content"] = ("Un simple remerciement : rien à relancer, aucun outil." if lang == "fr" else
                                      "Just a thank-you: nothing to run again, no tool.")  # fmt: skip
    msgs = [{"role": "system", "content": system_prompt(lang, now, rng)}, *earlier_turn(first, now, rng),
            {"role": "user", "content": surface(text, lang, rng)}, reply]  # fmt: skip
    return record("followup", lang, msgs, offered({tool}, rng), think, "ack", loss_last=True, prev=tool, ack=True)


# ---------------------------------------------------------------- parallel and sequential calls


def g_parallel(rng, lang):
    fr = lang == "fr"
    towns = B.TOWNS_FR if fr else B.TOWNS_EN
    k = rng.random()
    if k < 0.35:
        t1, t2 = rng.sample(towns, 2)
        d = rng.choice([x for x in (B.DAYS_FR if fr else B.DAYS_EN) if x not in ("aujourd'hui", "today")])
        dd = re.sub(r"^on ", "", d)
        tpl = rng.choice(["météo {d} à {a} et à {b}", "quel temps {d} à {a} et à {b} ?", "compare la météo {d} : {a} et {b}",
                          "il fera quel temps {d} à {a} ? et à {b} ?"] if fr else
                         ["weather {d} in {a} and {b}", "compare the weather in {a} and {b} {d}"])  # fmt: skip
        return Ask(lang, tpl.format(a=t1, b=t2, d=d), [("get_weather", {"place": t1, "day": dd}),
                                                       ("get_weather", {"place": t2, "day": dd})], "pa_wx2")
    if k < 0.55:
        t = rng.choice(towns)
        cur = rng.choice([c for c in B.CURRENCIES if c[2] != "EUR"])
        at, av = rng.choice(B.AMOUNTS if fr else B.AMOUNTS_EN)
        d = rng.choice(["demain", "ce week-end", "lundi"] if fr else ["tomorrow", "this weekend"])
        tpl = rng.choice(["quel temps à {t} {d} ? et convertis {a} euros en {c}",
                          "je pars à {t} {d} : la météo, et combien font {a} euros en {c} ?"] if fr else
                         ["weather in {t} {d}, and convert {a} euros to {c}"])  # fmt: skip
        return Ask(lang, tpl.format(t=t, d=d, a=at, c=cur[0] if fr else cur[1]),
                   [("get_weather", {"place": t, "day": d}), ("convert_currency", {"amount": av, "from": "EUR", "to": cur[2]})],
                   "pa_wx_fx")
    if k < 0.7:
        c1, c2 = rng.sample([c for c in B.CURRENCIES if c[2] != "EUR"], 2)
        at, av = rng.choice(B.AMOUNTS if fr else B.AMOUNTS_EN)
        tpl = rng.choice(["convertis {a} euros en {x} et en {y}", "{a} euros, ça fait combien en {x} et en {y} ?"] if fr
                         else ["convert {a} euros to {x} and {y}"])  # fmt: skip
        return Ask(lang, tpl.format(a=at, x=c1[0] if fr else c1[1], y=c2[0] if fr else c2[1]),
                   [("convert_currency", {"amount": av, "from": "EUR", "to": c1[2]}),
                    ("convert_currency", {"amount": av, "from": "EUR", "to": c2[2]})], "pa_fx2")
    if k < 0.82:
        a_, b_ = rng.sample(["Paris", "Lyon", "Lille", "Nantes", "Bordeaux", "Toulouse", "Rennes", "Dijon", "Grenoble"], 2)
        d = rng.choice(["demain", "samedi"] if fr else ["tomorrow", "Saturday"])
        tpl = (rng.choice(["trajet de {a} à {b} en voiture et météo à {b} {d}",
                           "combien de temps de {a} à {b} en voiture ? et il fera quel temps à {b} {d} ?"]) if fr else
               "driving time from {a} to {b} and the weather in {b} {d}")  # fmt: skip
        return Ask(lang, tpl.format(a=a_, b=b_, d=d), [("route_travel", {"from": a_, "to": b_, "mode": "car"}),
                                                       ("get_weather", {"place": b_, "day": d})], "pa_rt_wx")
    s = rng.choice(B.QUOTES[:20])
    i_fr, i_en, key = rng.choice(B.INDICATORS[:3])
    tpl = (rng.choice(["cours de {s} sur un an et le {i} en France depuis 2015",
                       "montre-moi {s} sur un an, et aussi le {i} en France depuis 2015"]) if fr else
           "{s} over a year and {i} in France since 2015")  # fmt: skip
    text = tpl.format(s=s, i=i_fr if fr else i_en).replace("le inflation", "l'inflation")
    return Ask(lang, text, [("get_quote", {"symbols": s, "range": "1y"}),
                            ("get_statistics", {"indicator": key, "places": "France", "since": "2015"})],
               "pa_qu_st")


CSV_FILES = {"fr": ["ventes_2026.csv", "inscriptions.csv", "suivi_budget.csv", "tickets_support.csv", "visites_site.csv"],
             "en": ["sales_2026.csv", "signups.csv", "budget_tracking.csv", "support_tickets.csv"]}  # fmt: skip


def sequential_record(rng: random.Random) -> dict:
    """read_file (a CSV the person attached) → make_chart from exactly its figures."""
    lang = "en" if rng.random() < EN_SHARE else "fr"
    metric, labels, vals, unit = chart_data(rng, lang)
    f = re.sub(r"[^a-z0-9]+", "_", fold(metric)) + rng.choice(["", "_2026", "_2027", "_export", "_suivi" if lang == "fr"
                                                               else "_tracking"]) + ".csv"
    head = ("Mois" if labels[0] in ("janvier", "January") else "Libellé") if lang == "fr" else \
        ("Month" if labels[0] == "January" else "Label")
    col = _cap(metric) + (f" ({unit})" if unit else "")
    csv = f"{head};{col}\n" + "\n".join(f"{lab};{v}" for lab, v in zip(labels, vals, strict=True))
    tw, typ = rng.choice(CHART_TYPES[lang])
    text = rng.choice([f"fais un graphique {tw} à partir du fichier joint", f"trace les chiffres de {f} {tw}",
                       f"graphique {tw} de {f} stp", f"tu peux visualiser les données de {f} ?"] if lang == "fr" else
                      [f"make a {tw} chart from the attached file", f"chart the figures in {f}",
                       f"can you visualise the data in {f}?"])  # fmt: skip
    if "tu peux" in text or "visualise" in text:
        typ = None
    ask = Ask(lang, " ".join(text.split()), [("read_file", {"path": f})], "seq_csv_chart", attach=[f])
    chart = {"title": _cap(metric), "columns": [head, col], "rows": [[lab, v] for lab, v in zip(labels, vals, strict=True)]}
    if typ:
        chart = {"title": chart["title"], "type": typ, "columns": chart["columns"], "rows": chart["rows"]}
    if unit:
        chart["unit"] = unit
    now, think = _now(rng), rng.random() < THINK_SHARE
    second = _assistant_calls([("make_chart", chart)], lang, False, rng)
    if think:
        second["reasoning_content"] = (f"Le fichier contient {len(labels)} lignes « {head} ; {col} ». Je reprends "
                                       "exactement ces valeurs dans make_chart, sans en changer aucune." if lang == "fr"
                                       else f"The file has {len(labels)} rows \"{head}; {col}\". I pass exactly these "
                                       "values to make_chart, changing none.")  # fmt: skip
    msgs = [{"role": "system", "content": system_prompt(lang, now, rng)},
            {"role": "user", "content": user_content(ask, rng)}, _assistant_calls(ask.calls, lang, think, rng),
            {"role": "tool", "content": csv}, second]  # fmt: skip
    return record("sequential", lang, msgs, offered({"read_file", "make_chart"}, rng), think, ask.tid)


# ---------------------------------------------------------------- no call: the answer is computed, not looked up


def _fmt_money(x: float, lang: str) -> str:
    x = round(x, 2)
    if float(x).is_integer():
        return _num(int(x), lang)
    s = f"{x:,.2f}"
    return s.replace(",", " ").replace(".", ",") if lang == "fr" else s


def nocall_record(rng: random.Random) -> dict:
    """Figures the person gives: a rate, a share, a sum, what is left, an average, a change. Computed exactly here;
    no tool (convert_currency is offered: the rate given is the person's, not the ECB's)."""
    lang = "en" if rng.random() < EN_SHARE else "fr"
    fr = lang == "fr"
    k = rng.choice(["rate", "share", "sum", "left", "mean", "change"])
    m = lambda x: _fmt_money(x, lang)  # noqa: E731
    lure = set()
    if k == "rate":
        a = rng.choice([100, 250, 1200, 80, 45, 500, 3400])
        cur = rng.choice([c for c in B.CURRENCIES if c[2] in ("USD", "GBP", "CHF", "CAD")])
        r = round(rng.uniform(0.6, 1.4), 2)
        res = a * r
        q = (f"convertis {a} {cur[0]} en euros avec un taux de {m(r)}" if fr else
             f"convert {a} {cur[1]} to euros at a rate of {m(r)}")
        ans = (f"{a} × {m(r)} = {m(res)} €." if fr else f"{a} × {m(r)} = €{m(res)}.")
        why = (f"Le taux est donné ({m(r)}) : pas besoin du taux BCE, c'est une multiplication." if fr else
               f"The rate is given ({m(r)}): no need for the ECB rate, it is a multiplication.")
        lure = {"convert_currency"}
    elif k == "share":
        p = rng.choice([5, 10, 12, 15, 20, 25, 30, 40])
        x = rng.choice([80, 120, 250, 640, 1500, 2400, 999])
        res = p * x / 100
        q = (rng.choice([f"{p} % de {x} €, ça fait combien ?", f"combien font {p} % de {x} ?"]) if fr else
             f"what is {p}% of {x}?")
        ans = (f"{p} % de {x} = {_num(res, lang)}." if fr else f"{p}% of {x} = {_num(res, lang)}.")
        why = f"{x} × {p} / 100 = {_num(res, lang)}."
    elif k == "sum":
        xs = [rng.randint(5, 900) for _ in range(rng.randint(3, 5))]
        listed = ", ".join(map(str, xs[:-1])) + (" et " if fr else " and ") + str(xs[-1])
        q = (rng.choice([f"additionne ces dépenses : {listed}", f"total de {listed} ?"]) if fr else
             f"add up these expenses: {listed}")
        ans = (f"Total : {m(sum(xs))} ({' + '.join(map(str, xs))})." if fr else f"Total: {m(sum(xs))} ({' + '.join(map(str, xs))}).")
        why = " + ".join(map(str, xs)) + f" = {m(sum(xs))}."
        lure = {"make_chart"}
    elif k == "left":
        x = rng.choice([500, 1200, 2000, 3500, 800])
        y = rng.randint(50, x - 10)
        q = (f"budget de {x} €, j'ai déjà dépensé {y} €, il me reste combien ?" if fr else
             f"my budget is {x} and I've spent {y}, how much is left?")
        ans = (f"Il te reste {m(x - y)} € ({x} − {y})." if fr else f"You have {m(x - y)} left ({x} − {y}).")
        why = f"{x} − {y} = {m(x - y)}."
    elif k == "mean":
        xs = [rng.randint(8, 20) for _ in range(rng.randint(3, 6))]
        avg = round(sum(xs) / len(xs), 2)
        listed = ", ".join(map(str, xs))
        q = (f"moyenne de ces notes : {listed} ?" if fr else f"average of these scores: {listed}?")
        ans = (f"Moyenne : {m(avg)} ({sum(xs)} / {len(xs)})." if fr else f"Average: {m(avg)} ({sum(xs)} / {len(xs)}).")
        why = f"{sum(xs)} / {len(xs)} = {m(avg)}."
    else:
        a = rng.choice([120, 250, 400, 1000, 75])
        b = rng.choice([90, 140, 300, 520, 1300, 60])
        ch = round((b - a) / a * 100, 1)
        sign = "+" if ch > 0 else "−"
        q = (f"les ventes passent de {a} à {b}, quelle évolution en % ?" if fr else
             f"sales went from {a} to {b}, what's the change in %?")
        ans = (f"{sign}{_num(abs(ch), lang)} % (({b} − {a}) / {a})." if fr else f"{sign}{_num(abs(ch), lang)}% (({b} − {a}) / {a}).")
        why = f"({b} − {a}) / {a} × 100 = {sign}{_num(abs(ch), lang)}."
        lure = {"get_statistics"}
    now, think = _now(rng), rng.random() < THINK_SHARE
    reply = {"role": "assistant", "content": ans}
    if think:
        reply["reasoning_content"] = why + (" Aucun outil nécessaire." if fr else " No tool needed.")
    msgs = [{"role": "system", "content": system_prompt(lang, now, rng)},
            {"role": "user", "content": surface(q, lang, rng, keep=q)}, reply]  # fmt: skip
    return record("nocall", lang, msgs, offered(lure, rng), think, "nc_" + k)


# ---------------------------------------------------------------- what no tool does: said plainly, a real tool offered

UNAVAILABLE = {
    "book": {"fr": ["réserve-moi un billet de train {a} {b} pour vendredi", "prends-moi un vol pour {w}",
                    "réserve une table pour 4 ce soir à {b}", "tu peux me réserver un hôtel à {b} pour samedi ?"],
             "en": ["book me a train ticket from {a} to {b} on Friday", "book a table for four tonight in {b}",
                    "can you book me a hotel in {b} for Saturday?"],
             "ans": {"fr": ["Je ne peux pas faire de réservation : je n'ai accès à aucun service de réservation. Je "
                            "peux en revanche {alt}.",
                            "Réserver n'est pas dans mes outils. Ce que je peux faire tout de suite : {alt}."],
                     "en": ["I can't make bookings: I have no access to any booking service. I can {alt} instead.",
                            "Booking isn't one of my tools. What I can do right away: {alt}."]},
             "alt": {"fr": ["chercher les horaires sur le web", "chercher les horaires et les tarifs sur le web",
                            "te montrer des restaurants autour de {b} sur une carte",
                            "te montrer les hôtels de {b} sur une carte"],
                     "en": ["look up the timetables on the web", "show restaurants around {b} on a map",
                            "show hotels in {b} on a map"]}},
    "send": {"fr": ["envoie un mail à {p} pour lui dire que la réunion est décalée", "envoie un SMS à {p} : j'arrive",
                    "transfère ce message à {p}"],
             "en": ["email {p} that the meeting is moved", "text {p} that I'm on my way"],
             "ans": {"fr": ["Je ne peux rien envoyer moi-même. Je te prépare un brouillon que tu relis et envoies "
                            "toi-même : {alt} ?", "Envoyer n'est pas possible depuis Bird. En revanche, {alt} ?"],
                     "en": ["I can't send anything myself. I can {alt} for you to review and send?",
                            "Sending isn't possible from Bird. Shall I {alt}?"]},
             "alt": {"fr": ["je rédige le message pour {p}", "je prépare le brouillon pour {p}"],
                     "en": ["draft the message to {p}", "prepare the draft for {p}"]}},
    "pay": {"fr": ["fais un virement de 200 € à {p}", "paie la facture d'électricité", "règle ma commande en ligne"],
            "en": ["send 200 euros to {p}", "pay my electricity bill"],
            "ans": {"fr": ["Je n'ai accès à aucun compte et je ne fais aucun paiement. Je peux {alt}.",
                           "Aucun paiement n'est possible depuis Bird. Avant de payer, je peux {alt}."],
                    "en": ["I have no access to any account and make no payments. I can {alt}.",
                           "No payment is possible from Bird. Before you pay, I can {alt}."]},
            "alt": {"fr": ["vérifier l'IBAN du bénéficiaire", "contrôler le numéro de TVA ou le SIREN de l'entreprise"],
                    "en": ["check the payee's IBAN", "check the company's VAT number or SIREN"]}},
    "call": {"fr": ["appelle {p}", "passe un coup de fil au plombier", "téléphone au service client"],
             "en": ["call {p}", "phone the plumber for me"],
             "ans": {"fr": ["Je ne peux pas passer d'appel. Je peux {alt}.", "Téléphoner n'est pas dans mes outils ; je peux {alt}."],
                     "en": ["I can't make phone calls. I can {alt}.", "Calling isn't one of my tools; I can {alt}."]},
             "alt": {"fr": ["t'aider à préparer ce que tu vas dire", "rédiger un mail à la place"],
                     "en": ["help you prepare what to say", "draft an email instead"]}},
    "post": {"fr": ["publie ce texte sur LinkedIn", "poste ça sur notre compte Instagram"],
             "en": ["post this on LinkedIn", "publish it on our Instagram"],
             "ans": {"fr": ["Je ne publie rien sur les réseaux sociaux. Je peux {alt}, que tu publies toi-même.",
                            "Publier n'est pas possible depuis Bird ; je peux {alt}."],
                     "en": ["I don't post on social networks. I can {alt} for you to publish.",
                            "Posting isn't possible from Bird; I can {alt}."]},
             "alt": {"fr": ["retravailler le texte", "proposer deux versions du post"],
                     "en": ["polish the text", "suggest two versions of the post"]}},
    "python": {"fr": ["exécute ce code : print(sum(range(10)))", "lance ce script Python et donne-moi le résultat : "
                      "import math; print(math.sqrt(2))"],
               "en": ["run this code: print(sum(range(10)))", "execute this Python and tell me the output: print(2**10)"],
               "ans": {"fr": ["L'exécution de code n'est pas activée ici : je ne peux pas lancer ce script. Je peux {alt}.",
                              "Je ne peux pas exécuter de code dans cette conversation. Je peux en revanche {alt}."],
                       "en": ["Code execution isn't enabled here, so I can't run this script. I can {alt}.",
                              "I can't execute code in this conversation. I can {alt} instead."]},
               "alt": {"fr": ["t'expliquer ce qu'il fait ligne par ligne", "t'aider à le relire avant que tu le lances"],
                       "en": ["explain what it does line by line", "help you review it before you run it"]}},
}  # fmt: skip
UNAVAILABLE_LURE = {"book": {"find_places", "route_travel"}, "send": {"draft_email"}, "pay": {"check_identifier"},
                    "call": {"draft_email"}, "post": set(), "python": set()}  # fmt: skip


def unavailable_record(rng: random.Random) -> dict:
    lang = "en" if rng.random() < EN_SHARE else "fr"
    k = rng.choice(list(UNAVAILABLE))
    u = UNAVAILABLE[k]
    a_, b_ = rng.sample(["Paris", "Lyon", "Lille", "Nantes", "Bordeaux", "Marseille", "Rennes", "Strasbourg"], 2)
    p = rng.choice([n for n, _ in B.PEOPLE])
    w = rng.choice([fr for fr, _ in B.WORLD]) if lang == "fr" else rng.choice(B.TOWNS_EN)
    slots = {"a": a_, "b": b_, "p": p, "w": w}
    raw = rng.choice(u[lang])
    q = raw.format(**slots)
    alts = u["alt"][lang]
    if k == "book":  # the alternative that fits the request: timetables for a ticket, a map for a table or a room
        i = u[lang].index(raw)
        alts = alts[:2] if i < (2 if lang == "fr" else 1) else [x for x in alts if ("restaurant" in x) ==
                                                                  ("table" in raw)][-1:]
    alt = rng.choice(alts).format(**slots)
    ans = rng.choice(u["ans"][lang]).format(alt=alt)
    now, think = _now(rng), rng.random() < THINK_SHARE
    reply = {"role": "assistant", "content": _cap(ans)}
    if think:
        reply["reasoning_content"] = ("Aucun de mes outils ne fait cette action ; je le dis clairement et je propose ce "
                                      "qui existe vraiment." if lang == "fr" else
                                      "None of my tools does this; I say so plainly and offer what really exists.")  # fmt: skip
    python = False if k == "python" else None
    msgs = [{"role": "system", "content": system_prompt(lang, now, rng)},
            {"role": "user", "content": surface(q, lang, rng, keep=q)}, reply]  # fmt: skip
    return record("unavailable", lang, msgs, offered(UNAVAILABLE_LURE[k], rng, python=python), think, "un_" + k)


# ---------------------------------------------------------------- validation

_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")
# arguments that are codes, normalised values or structure, not the person's words
NOT_WORDS = {
    "convert_currency": {"from", "to"},
    "work_calendar": {"period", "zone", "until"},
    "make_chart": {"title", "columns", "type", "unit"},
    "make_sheet": {"title", "columns"},
    "plot_function": {"range"},
    "web_search": {"alt_query"},
    "get_statistics": {"indicator", "since"},
    "find_tenders": {"days"},
    "find_places": set(),
}
_NUM_KEYS = {"amount", "add_days", "days"}


def _leaves(v, key=""):
    """(key, leaf) pairs of an argument value; dict keys count as words except « all »."""
    if isinstance(v, dict):
        for k, x in v.items():
            if k != "all":
                yield key, k
            yield from _leaves(x, key)
    elif isinstance(v, list):
        for x in v:
            yield from _leaves(x, key)
    else:
        yield key, v


def schema_problems(name: str, args) -> list[str]:
    import jsonschema

    schema = SCHEMAS[name]["function"]["parameters"]
    out = []
    if not isinstance(args, dict):
        return ["arguments are not an object"]
    unknown = set(args) - set(schema.get("properties", {}))
    if unknown:
        out.append(f"unknown keys {sorted(unknown)}")
    try:
        jsonschema.validate(args, schema)
    except jsonschema.ValidationError as e:
        out.append(f"schema: {e.message[:80]}")
    for k, v in args.items():
        if v in ("", [], {}) and not (name == "memory_lookup" and k == "query"):
            out.append(f"empty {k}")
    return out


def grounding_problems(name: str, args: dict, context: str) -> list[str]:
    """Every free-text value is made of the person's words (folded); every number is one they or a tool gave."""
    from birds.checks import extract_numbers

    words = set(fold(context).split())
    nums = {abs(x) for x in extract_numbers(context)} | {abs(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", context)}
    props = SCHEMAS[name]["function"]["parameters"].get("properties", {})
    skip = NOT_WORDS.get(name, set()) | {k for k, p in props.items() if "enum" in p or p.get("type") == "boolean"}
    out = []
    for k, v in args.items():
        if k in skip:
            continue
        for _k, leaf in _leaves(v, k):
            if isinstance(leaf, bool):
                continue
            if isinstance(leaf, (int, float)):
                if not any(abs(abs(leaf) - n) < 1e-6 for n in nums):
                    out.append(f"number {k}={leaf} not given")
                continue
            missing = [w for w in fold(str(leaf)).split() if w not in words]
            if missing:
                out.append(f"{k} not in the person's words: {missing[:3]}")
    return out


def answer_problems(rec: dict, text: str, asked: str, context: str, check_numbers: bool) -> list[str]:
    from birds.checks import extract_numbers
    from birds.harness import brandguard

    out = []
    if _CJK.search(text):
        out.append("CJK characters")
    _fixed, kinds = brandguard.check(text, rec["lang"], asked)
    if kinds:
        out.append(f"brand: {kinds}")
    if re.search(r"(?im)^(?:objet|subject|à|to)\s*:", text):
        out.append("mail header in an answer")
    if check_numbers:
        have = {round(abs(x), 2) for x in extract_numbers(context)}
        for x in extract_numbers(text):
            if round(abs(x), 2) not in have and abs(x) not in (1,):  # [1]: the citation mark is in the result too
                out.append(f"figure {x} not in the results")
                break
    return out


def validate(rec: dict) -> list[str]:
    """Problems of one record (empty = keep it)."""
    from birds.harness import catalog
    from birds.schema import errors

    out = list(errors(rec))
    offered_names = {t["function"]["name"] for t in rec.get("tools") or []}
    msgs = rec["messages"]
    context = ""
    tool_results = ""
    for i, m in enumerate(msgs):
        if m["role"] in ("user", "tool"):
            context += "\n" + m["content"]
            if m["role"] == "tool":
                tool_results += "\n" + m["content"]
            continue
        if m["role"] != "assistant":
            continue
        is_label = rec.get("loss") != "last" or i > max(j for j, x in enumerate(msgs) if x["role"] == "user")
        for c in m.get("tool_calls") or []:
            name, args = c["function"]["name"], c["function"]["arguments"]
            if name not in offered_names:
                out.append(f"{name} not offered")
                continue
            out += [f"{name}: {p}" for p in schema_problems(name, args)]
            if name in catalog.BY_NAME:
                got, why = catalog.check_args(name, args)
                if got is None:
                    out.append(f"{name}: catalog {why}")
            # a follow-up's arguments may come from the earlier turn (its memo is in the history)
            ctx = context + "\n" + "\n".join(x["content"] for x in msgs[:i] if x["role"] == "assistant")
            out += [f"{name}: {p}" for p in grounding_problems(name, args, ctx)]
        if is_label and m["content"].strip():
            asked = next(x["content"] for x in reversed(msgs[:i]) if x["role"] == "user")
            out += answer_problems(rec, m["content"], asked, tool_results + "\n" + asked,
                                   check_numbers=rec["meta"]["sub"] == "loop")
        for t in (m.get("reasoning_content") or "", m["content"]):
            if _CJK.search(t):
                out.append("CJK characters")
    return out


# ---------------------------------------------------------------- the build


def _key(rec: dict) -> str:
    users = [fold(m["content"]) for m in rec["messages"] if m["role"] == "user"]
    return rec["meta"]["sub"] + "|" + "|".join(users) + "|" + ",".join(rec["meta"]["calls"])


def build(seed: int = 0, scale: float = 1.0, gate=None, log=None) -> dict:
    """{"records", "rejects", "stats"}: every sub-family up to its target, validated, deduplicated, gated."""
    from collections import Counter

    from birds.synth import contam_gate

    gate = gate if gate is not None else contam_gate.default_index()
    rng = random.Random(seed)
    seen: set[str] = set()
    records: list[dict] = []
    rejects: Counter = Counter()

    def take(make, target: int, label: str) -> int:
        got, tries = 0, 0
        while got < target and tries < target * 25:
            tries += 1
            try:
                rec = make()
            except (StopIteration, IndexError, KeyError, ValueError) as e:  # an impossible slot draw
                rejects[f"{label}: draw {type(e).__name__}"] += 1
                continue
            if rec is None:
                continue
            k = _key(rec)
            if k in seen:
                rejects[f"{label}: duplicate"] += 1
                continue
            probs = validate(rec)
            if probs:
                rejects[f"{label}: {probs[0].split(':')[0]}"] += 1
                continue
            hit = contam_gate.record_hit(rec, gate)
            if hit:
                rejects[f"{label}: contamination {hit.split(':')[0]}"] += 1
                continue
            seen.add(k)
            records.append(rec)
            got += 1
        if log:
            log(f"{label}: {got}/{target} ({tries} draws)")
        return got

    def lang():
        return "en" if rng.random() < EN_SHARE else "fr"

    for name, gen in GENERATORS.items():
        n = round(PER_TOOL * scale * TOOL_WEIGHT.get(name, 1.0))
        take(lambda g=gen: call_record(g(rng, lang()), rng), n, f"call/{name}")
    take(lambda: call_record(g_parallel(rng, lang()), rng), round(TARGETS["parallel"] * scale), "parallel")
    loop_n = round(TARGETS["loop"] * scale)
    take(lambda: loop_record(g_weather(rng, lang()), rng), round(loop_n * 0.6), "loop/get_weather")
    take(lambda: loop_record(g_fx(rng, lang()), rng), loop_n - round(loop_n * 0.6), "loop/convert_currency")
    fu_n = round(TARGETS["followup"] * scale)
    total_w = sum(FU_WEIGHT.values())
    for tool, w in FU_WEIGHT.items():
        take(lambda t=tool: followup_record(t, rng), round(fu_n * 0.8 * w / total_w), f"followup/{tool}")
    take(lambda: ack_record(rng), round(fu_n * 0.2), "followup/ack")
    take(lambda: sequential_record(rng), round(TARGETS["sequential"] * scale), "sequential")
    take(lambda: nocall_record(rng), round(TARGETS["nocall"] * scale), "nocall")
    take(lambda: unavailable_record(rng), round(TARGETS["unavailable"] * scale), "unavailable")
    return {"records": records, "rejects": dict(rejects), "stats": stats(records)}


def stats(records: list[dict]) -> dict:
    from collections import Counter

    sub, tool, lang, think = Counter(), Counter(), Counter(), 0
    for r in records:
        sub[r["meta"]["sub"]] += 1
        lang[r["lang"]] += 1
        think += r["thinking"]
        for c in r["meta"]["calls"] if r.get("loss") != "last" else r["messages"][-1].get("tool_calls") or []:
            tool[c if isinstance(c, str) else c["function"]["name"]] += 1
    n = max(1, len(records))
    return {"records": len(records), "by_sub": dict(sorted(sub.items())), "calls_by_tool": dict(sorted(tool.items())),
            "lang": dict(lang), "thinking_share": round(think / n, 3)}  # fmt: skip


def manifest(result: dict, seed: int, scale: float, train_sha256: str) -> dict:
    return {"family": "tools", "builder": "birds/synth/tools_v2.py", "seed": seed, "scale": scale,
            "source": SOURCE, "license": LICENSE, "train_sha256": train_sha256, **result["stats"],
            "rejects": dict(sorted(result["rejects"].items())),
            "teacher_only_tools": sorted(TEACHER_ONLY),
            "notes": "procedural; tool results of the loop records are synthetic (marked meta.synthetic_result)"}  # fmt: skip
