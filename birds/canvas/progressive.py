"""Progressive decks and documents: the model plans, the harness gathers, the model writes slide by slide, the
harness checks (docs/CANVAS.md § 11).

    plan    ONE generation, structured output validated here: audience, key message, 6-12 slides (4-8 sections),
            for each its intent, layout, the visual it needs (picture query, chart from which data, key figures,
            table, timeline…) and the facts it needs
    gather  Faucon / Chouette only, in parallel, within a budget: web search + one page read per slide that needs
            facts (sources kept), official series for a chart (get_statistics: Eurostat, World Bank, INSEE), and
            for every level the free-licence picture search (Openverse, Commons: licence checked, birds.canvas.images)
    write   one short generation per slide or section, given ITS facts and visual; each one appears in the canvas
            as soon as it is written (the outline first, then the slides filling in, pictures and charts arriving)
    check   in code: every figure written must be in the request, the facts or a chart's data (else the point is
            dropped), no wall of text, a slide left empty is filled from its facts, a picture that was not found
            becomes a DESIGNED placeholder (``missing``: « Image à ajouter » in the canvas, never text), sources
            numbered in reading order

research  every level, before the plan: a deck or a document about something real gets its subject sheet
            (birds.harness.grounding: Wikipedia / Wikidata card, else one web search), given to the plan and to
            every write as numbered facts; with none, the file says it was written without research

Colibri / Hirondelle: research + plan + pictures + write (no per-slide web, no statistics). Faucon / Chouette (and Albatros outside the
team): the whole pipeline. Progress is sent as calm lines (``canvas_progress``): « Plan : 8 diapositives »,
« 5 images trouvées », « 2 graphiques à partir d'Eurostat ».

The widgets come from tool results only: a chart is the series get_statistics returned, a picture is the file the
search found and re-encoded, a source is a page that was read. The model writes text and chooses; the harness
fetches, places and verifies. When the plan cannot be read, the caller falls back on the single-generation path.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import dsl, images

FLAG = "BIRD_CANVAS_PROGRESSIVE"  # "0": off (the single-generation path, measured as « before »)
FULL_LEVELS = ("faucon", "chouette", "albatros")
VISUALS = ("image", "chart", "kpi", "table", "diagram", "timeline", "steps", "compare", "cards", "quote", "none")
DATA = ("none", "request", "web", "statistics")
INDICATORS = ("unemployment", "inflation", "gdp", "gdp_growth", "population", "birth_rate", "fertility", "electricity",
              "exports", "creations")  # the data engine's series (birds.harness.tools.opendata.stats.PRESETS)
LAYOUTS = tuple(x for x in dsl.LAYOUT_NAMES if x not in ("agenda", "closing", "code"))
BOUNDS = {"deck": (6, 12), "doc": (4, 8)}
# the count the user asked for (« présentation de 5 diapos », « a short presentation (3 slides) », « document d'une
# page »): a hint read in the words, bounded; live 02/12/2026, 5 asked gave 8 slides, 3 asked gave 7 (in 48 s)
_NUMBERS = {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
            "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "eight": 8, "nine": 9, "ten": 10}  # fmt: skip
_COUNT = re.compile(
    r"\b(?P<n>\d{1,2}|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|two|three|four|five|seven|eight|nine|ten)\s*"
    r"(?:-\s*)?(?P<unit>diapos?(?:itives?)?|slides?|transparents?|sections?|parties|chapitres?|chapters?|parts|pages?)\b",
    re.I,
)
_ONE_PAGE = re.compile(r"\b(?:d['’]\s*une\s+page|une\s+seule\s+page|en\s+une\s+page|one[- ]page(?:r)?|single[- ]page|"
                       r"une\s+page|1\s+page)\b", re.I)  # fmt: skip
_SHORT = re.compile(r"\b(?:courte?s?|bri[èe]ve?s?|short|brief|concise)\b", re.I)
MAX_COUNT = 20


def bounds(kind: str, words: str = "", free: bool = False) -> tuple[int, int]:
    """(fewest, most) slides or sections for this request: the count asked (cover excluded), else « une page » (2-3
    sections), « court / short » (3-5), else the defaults (BOUNDS). ``free``: a model with the free canvas
    (birds/canvas/free.py) plans longer decks and documents (FREE_BOUNDS, up to FREE_MAX_COUNT)."""
    from . import free as fr

    lo, hi = fr.FREE_BOUNDS[kind] if free else BOUNDS[kind]
    top = fr.FREE_MAX_COUNT if free else MAX_COUNT
    w = words or ""
    m = _COUNT.search(w)
    if m:
        raw = m.group("n").lower()
        n = int(raw) if raw.isdigit() else _NUMBERS.get(raw, 0)
        unit = m.group("unit").lower()
        if n and unit.startswith("page") and kind == "doc":
            if free and n > 1:  # a section of a free document is about a page long
                return min(top, n), min(top, n + 4)
            return (2, 3) if n == 1 else (min(MAX_COUNT, n + 1), min(MAX_COUNT, 2 * n + 1))
        if n and not unit.startswith("page"):
            n = max(2, min(top, n))
            return n, n
    if kind == "doc" and _ONE_PAGE.search(w):
        return 2, 3
    if _SHORT.search(w):
        return 3, 5
    return lo, hi
def evidence_cap(kind: str, words: str, lines: int) -> int | None:
    """The most slides a researched subject can fill with distinct facts: about two sourced facts a slide (a
    Wikipedia stub of six lines makes 3 or 4 slides, never ten that repeat the same five facts: seen live
    04/12/2026, « la Boulogne »). None when the request names a count or the sheet is rich enough."""
    if not lines or bounds(kind, words) != BOUNDS[kind]:
        return None
    cap = max(3, (lines + 1) // 2 + 1)
    return cap if cap < BOUNDS[kind][1] else None


PLAN_TOKENS = 1600
BRIEF_TOKENS = 340
BRIEF = {
    "fr": ("[Cadrage] Avant d'écrire le plan de ce document, réfléchis par écrit, en 8 lignes au plus, sans rédiger "
           "le document :\n1. Lecteur : qui le lit, et ce qu'il doit pouvoir décider ou faire après.\n"
           "2. Questions : les 5 à 8 questions précises auxquelles le document doit répondre, dans l'ordre.\n"
           "3. À chercher : les faits, chiffres, dates, acteurs ou textes à trouver pour y répondre (sans en "
           "inventer aucun).\n4. À éviter : ce qui serait creux ou hors sujet ici."),
    "en": ("[Framing] Before writing this document's plan, think in writing, in 8 lines at most, without writing the "
           "document:\n1. Reader: who reads it, and what they must be able to decide or do afterwards.\n"
           "2. Questions: the 5 to 8 precise questions the document must answer, in order.\n"
           "3. To look up: the facts, figures, dates, players or texts to find in order to answer them (invent "
           "none).\n4. To avoid: what would be hollow or off-topic here."),
}


def _brief_clean(raw: str) -> str:
    """The framing notes kept for the plan: plain lines, no figure (a number written from memory before any research
    must not reach the plan as a fact), bounded."""
    text = raw.rpartition("</think>")[2] if "</think>" in raw else raw
    lines = []
    for ln in text.splitlines():
        ln = " ".join(ln.split())
        if len(ln) < 8 or ln.startswith(("{", "```", "#")):
            continue
        ln = re.sub(r"\d[\d\u00a0\u202f .,]*\d(?:\s?(?:%|€|\$|millions?|milliards?|billions?))?"
                    r"|\d\s?(?:%|€|\$|millions?|milliards?|billions?)", "…", ln)
        lines.append(ln[:260])
    return "\n".join(lines[:10])[:1400]
WRITE_TOKENS = {"deck": 460, "doc": 900}
REWRITE_ROOM = 1.8  # a write cut by the length limit is written again once with this much more room
REWRITE_MIN_S = 20.0  # … when the pipeline still has this long
WORKERS = 5
GATHER_SECONDS = 38.0  # web + statistics, all slides together (Faucon / Chouette)
MAX_READS = 6  # pages read in one deck (one per slide that needs facts, the first ones)
MAX_FACTS = 4  # facts given to one slide
FACT_CHARS = 240
MAX_POINTS = {"deck": 6, "doc": 8}
POINT_CHARS = 220

_CITE = re.compile(r"\[\^?(\d{1,2})\]")

DEPTH_FLAG = "BIRD_CANVAS_DEPTH"  # "classic": the budgets of before 09/12/2026 (the « before » arm of a measure)


@dataclass(frozen=True)
class Depth:
    """How far a document is taken, by Mode Réflexion level. Before 09/12/2026 Faucon, Chouette and Albatros ran the
    very same pipeline (one page read per section, 900 tokens a section, no reasoning, one review): a deeper level
    bought nothing, and documents came out thin. ``deep`` is False for the classic budgets (decks, fast levels)."""

    deep: bool = False
    write_tokens: int = 0  # 0: WRITE_TOKENS[kind]
    reads: int = MAX_READS  # pages read in the whole document
    gather_s: float = GATHER_SECONDS
    facts: int = MAX_FACTS  # facts handed to one section
    fact_chars: int = FACT_CHARS
    pages: int = 1  # pages read for one section (distinct sites)
    extract: int = 1400  # characters of evidence kept from a page
    review_rounds: int = 1
    review_chars: int = 700  # what the reviewer sees of each section
    think: bool = False  # the sections are written after a reasoning (the model's own, kept out of the document)
    think_tokens: int = 0
    brief: bool = False  # a framing step before the plan: reader, questions to answer, facts to look for
    min_words: int = 0  # a section with sources that stays under this is written again once, told why
    sheet_s: float = 0.0  # 0: grounding's own budget for the subject sheet


_CLASSIC = Depth()
_DEEP = {
    "faucon": Depth(True, 1300, 8, 48.0, 6, 320, 2, 2200, 1, 1200, False, 0, True, 110, 14.0),
    "chouette": Depth(True, 1500, 10, 60.0, 7, 360, 2, 2600, 2, 1500, True, 420, True, 130, 18.0),
    "albatros": Depth(True, 1700, 12, 72.0, 8, 400, 3, 3000, 2, 1500, True, 600, True, 150, 20.0),
}


def depth_profile(kind: str, level: str | None) -> Depth:
    """The budgets of this turn: deep for a document at Faucon and beyond, classic otherwise."""
    if kind != "doc" or os.environ.get(DEPTH_FLAG, "") == "classic":
        return _CLASSIC
    return _DEEP.get(level or "", _CLASSIC)


def enabled() -> bool:
    return os.environ.get(FLAG, "1") != "0"


def depth_of(level: str | None) -> str:
    return "full" if level in FULL_LEVELS else "fast"


# ------------------------------------------------------------------ 1. the plan (structured output)


def schema(kind: str, words: str = "", free: bool = False) -> dict:
    lo, hi = bounds(kind, words, free)
    item = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 90},
            "intent": {"type": "string", "maxLength": 200},
            "layout": {"type": "string", "enum": list(LAYOUTS) + (["grid"] if free and kind == "deck" else [])},
            "visual": {"type": "string", "enum": list(VISUALS)},
            "image_query": {"type": "string", "maxLength": 60},
            "data": {"type": "string", "enum": list(DATA)},
            "indicator": {"type": "string", "enum": ["", *INDICATORS]},
            "chart_type": {"type": "string", "enum": ["", *dsl.CHART_TYPES]},
            "places": {"type": "string", "maxLength": 80},
            "since": {"type": "string", "maxLength": 10},
            "search": {"type": "string", "maxLength": 120},
            "facts": {"type": "array", "items": {"type": "string", "maxLength": 200}, "maxItems": 4},
        },
        "required": ["title", "intent", "layout", "visual", "data"],
    }
    key = "slides" if kind == "deck" else "sections"
    out = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "maxLength": 110},
            "subtitle": {"type": "string", "maxLength": 140},
            "audience": {"type": "string", "maxLength": 120},
            "message": {"type": "string", "maxLength": 240},
            "cover_image": {"type": "string", "maxLength": 60},
            key: {"type": "array", "items": item, "minItems": lo, "maxItems": hi},
        },
        "required": ["title", "audience", "message", key],
    }
    if free:  # the free canvas: the model's own style and, for a document, its pages (free.settle checks them)
        from . import tokens

        out["properties"]["style"] = {
            "type": "object", "additionalProperties": False,
            "properties": {"accent": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"},
                           "accent2": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"},
                           "font_head": {"enum": list(tokens.SAFE_FONTS)}, "font_body": {"enum": list(tokens.SAFE_FONTS)},
                           "density": {"enum": list(tokens.DENSITIES)}}}  # fmt: skip
        if kind == "doc":
            out["properties"]["pages"] = {
                "type": "object", "additionalProperties": False,
                "properties": {"cover": {"type": "boolean"}, "toc": {"type": "boolean"},
                               "numbered": {"type": "boolean"}}}  # fmt: skip
    return out


PLAN = {
    "deck": {
        "fr": (
            "[Plan] Avant d'écrire la présentation demandée, écris son plan, en JSON uniquement :\n"
            '{{"title": "<titre>", "subtitle": "<sous-titre court>", "audience": "<le public>", '
            '"message": "<le message clé, une phrase>", "cover_image": "<2 à 4 mots en anglais>", '
            '"slides": [{{"title": "<titre de la diapositive>", "intent": "<ce qu\'elle doit faire comprendre>", '
            '"layout": "<{layouts}>", "visual": "<image|chart|kpi|table|diagram|timeline|steps|compare|cards|quote|none>", '
            '"image_query": "<ce qu\'on voit sur la photo, 2 à 5 mots en anglais, si visual=image>", "data": "<none|request|web|statistics>", '
            '"indicator": "<{indicators}, si data=statistics>", "places": "<pays ou villes, si data=statistics>", '
            '"since": "<année de début>", "chart_type": "<si visual=chart : line pour une évolution dans le temps, bar '
            'pour comparer, pie pour les parts d\'un tout (5 au plus)>","search": "<requête web, si data=web>", '
            '"facts": ["<un fait de la demande à reprendre>"]}}]}}\n'
            "Règles : {lo} à {hi} diapositives, une idée chacune, dans un ordre qui raconte une histoire ; un "
            "visuel là où il aide, varié (image sur 2 à 4 diapositives, chiffres clés s'il y a de vrais chiffres, "
            "frise s'il y a des dates, étapes pour une méthode ou un processus, comparaison) ; visual=none convient "
            "très bien ; un graphique seulement à partir de vraies données : data=statistics pour une "
            "série officielle (chômage, inflation, PIB, croissance, population, prix de l'électricité, exportations, "
            "créations d'entreprises), data=request pour les chiffres donnés dans la demande ; data=web quand la "
            "diapositive a besoin de faits ou de chiffres précis ; aucun chiffre dans facts qui ne soit dans la "
            "demande. Une photo montre une chose réelle (un lieu, un objet, des gens) : jamais une statistique, une "
            "évolution ou un chiffre, qui sont un graphique (chart) ou des chiffres clés (kpi)."
        ),
        "en": (
            "[Plan] Before writing the requested deck, write its plan, in JSON only:\n"
            '{{"title": "<title>", "subtitle": "<short subtitle>", "audience": "<the audience>", '
            '"message": "<the key message, one sentence>", "cover_image": "<2 to 4 words>", '
            '"slides": [{{"title": "<slide title>", "intent": "<what it must get across>", '
            '"layout": "<{layouts}>", "visual": "<image|chart|kpi|table|diagram|timeline|steps|compare|cards|quote|none>", '
            '"image_query": "<what the photo shows, 2 to 5 words, if visual=image>", "data": "<none|request|web|statistics>", '
            '"indicator": "<{indicators}, if data=statistics>", "places": "<countries or towns, if '
            'data=statistics>", "since": "<start year>", "chart_type": "<if visual=chart: line for a trend over time, bar to '
            'compare, pie for the parts of a whole (5 at most)>","search": "<web query, if data=web>", '
            '"facts": ["<a fact of the request to use>"]}}]}}\n'
            "Rules: {lo} to {hi} slides, one idea each, in an order that tells a story; a visual where it helps, "
            "varied (a picture on 2 to 4 slides, key figures when there are real figures, a timeline when there are "
            "dates, steps for a method or a process, comparison); visual=none is fine; a chart only from real "
            "data: data=statistics for an official series (unemployment, inflation, GDP, growth, population, "
            "electricity prices, exports, business start-ups), data=request for figures given in the request; "
            "data=web when the slide needs precise facts or figures; no figure in facts that is not in the request. A photo "
            "shows a real thing (a place, an object, people): never a statistic, a trend or a figure, which are a chart "
            "or key figures (kpi)."
        ),
    },
    "doc": {
        "fr": (
            "[Plan] Avant d'écrire le document demandé, écris son plan, en JSON uniquement :\n"
            '{{"title": "<titre>", "subtitle": "<sous-titre court>", "audience": "<le lecteur>", '
            '"message": "<ce que le lecteur doit retenir, une phrase>", '
            '"sections": [{{"title": "<titre de section>", "intent": "<ce qu\'elle doit établir>", '
            '"layout": "bullets", "visual": "<image|chart|kpi|table|diagram|timeline|steps|compare|none>", '
            '"image_query": "<ce qu\'on voit sur la photo, 2 à 5 mots en anglais, si visual=image>", "data": "<none|request|web|statistics>", '
            '"indicator": "<{indicators}, si data=statistics>", "places": "<pays ou villes>", '
            '"since": "<année de début>", "chart_type": "<si visual=chart : line pour une évolution dans le temps, bar '
            'pour comparer, pie pour les parts d\'un tout (5 au plus)>","search": "<requête web, si data=web>", '
            '"facts": ["<un fait de la demande à reprendre>"]}}]}}\n'
            "Règles : {lo} à {hi} sections, d'abord celles que la demande nomme ; un tableau, un graphique ou une "
            "figure là où ils aident ; un graphique seulement à partir de vraies données (data=statistics : "
            "chômage, inflation, PIB, croissance, population, prix de l'électricité, exportations, créations "
            "d'entreprises ; data=request : les chiffres de la demande) ; data=web quand la section a besoin de "
            "faits précis ; aucun chiffre dans facts qui ne soit dans la demande ; une photo sur 1 ou 2 sections quand le "
            "sujet se montre (un lieu, un objet, une scène), jamais pour une statistique."
        ),
        "en": (
            "[Plan] Before writing the requested document, write its plan, in JSON only:\n"
            '{{"title": "<title>", "subtitle": "<short subtitle>", "audience": "<the reader>", '
            '"message": "<what the reader must remember, one sentence>", '
            '"sections": [{{"title": "<section title>", "intent": "<what it must establish>", '
            '"layout": "bullets", "visual": "<image|chart|kpi|table|diagram|timeline|steps|compare|none>", '
            '"image_query": "<what the photo shows, 2 to 5 words, if visual=image>", "data": "<none|request|web|statistics>", '
            '"indicator": "<{indicators}, if data=statistics>", "places": "<countries or towns>", '
            '"since": "<start year>", "chart_type": "<if visual=chart: line for a trend over time, bar to '
            'compare, pie for the parts of a whole (5 at most)>","search": "<web query, if data=web>", '
            '"facts": ["<a fact of the request to use>"]}}]}}\n'
            "Rules: {lo} to {hi} sections, the ones the request names first; a table, a chart or a figure where it "
            "helps; a chart only from real data (data=statistics: unemployment, inflation, GDP, growth, population, "
            "electricity prices, exports, business start-ups; data=request: the figures of the request); data=web "
            "when the section needs precise facts; no figure in facts that is not in the request; a photo on 1 or 2 "
            "sections when the subject can be shown (a place, an object, a scene), never for a statistic."
        ),
    },
}


def plan_message(words: str, kind: str, lang: str, depth: str = "full", sheet: str = "", cap: int | None = None,
                 free: bool = False) -> str:  # fmt: skip
    lo, hi = bounds(kind, words, free)
    if depth == "fast" and (lo, hi) == BOUNDS[kind]:
        hi = min(hi, lo + 2)
    if cap:
        hi = min(hi, cap)
        lo = min(lo, max(3, hi - 1))
    lg = "en" if lang == "en" else "fr"
    out = words + "\n\n" + (sheet + "\n" if sheet else "") + PLAN[kind][lg].format(lo=lo, hi=hi, layouts="|".join(LAYOUTS),
                                                    indicators="|".join(INDICATORS))  # fmt: skip
    if free:
        from . import free as fr

        out += "\n" + fr.plan_note(kind, lang, lo, hi)
    return out


@dataclass
class Item:
    title: str
    intent: str = ""
    layout: str = ""
    visual: str = "none"
    query: str = ""
    data: str = "none"
    indicator: str = ""
    places: str = ""
    since: str = ""
    search: str = ""
    chart_type: str = ""  # the planner's choice for a chart of data (line, bar, pie); chartsense guards it
    facts: list[str] = field(default_factory=list)  # from the request only (checked)
    ideas: list[str] = field(default_factory=list)  # planned facts no source carries: an intention, never a fact


@dataclass
class Outline:
    kind: str
    title: str
    subtitle: str = ""
    audience: str = ""
    message: str = ""
    cover: str = ""
    items: list[Item] = field(default_factory=list)
    style: dict = field(default_factory=dict)  # the free canvas: the model's style (free.settle checks it)
    pages: dict = field(default_factory=dict)  # … and a document's pages (cover, contents, numbering)


def _s(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n].strip()


def _json(raw: str):
    s = re.sub(r"^\s*<think>.*?</think>\s*", "", str(raw or ""), flags=re.S)
    s = re.sub(r"^```(?:json)?\s*|\s*```\s*$", "", s.strip())
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(s[a : b + 1])
    except ValueError:
        from birds.harness import crew_checks as cc

        try:
            return cc.json_repair(s[a : b + 1])
        except Exception:  # noqa: BLE001 - unreadable: None, the caller falls back
            return None


_ECHO = set("""uniquement seulement only if si none aucun aucune image images photo photos picture visual visuel anglais
english mots words requete query slide diapositive section une des les the and for with pour avec dans sur""".split())


def _picture_words(query: str) -> list[str]:
    """The words of a picture query that describe something (not an echo of the plan's instructions)."""
    from birds.harness import crew_checks as cc

    return [w for w in cc.fold(query).split() if len(w) >= 3 and w not in _ECHO and w not in images.FLUFF]


# a web query or result about a « Bird » (in a deck about Bird itself, only Bird's official card speaks for it)
_BIRD_WORD = re.compile(r"\bbirds?\b|\bdubrou\b|askbird", re.I)
_COMMON = set("""avec dans pour plus moins entre comme leur leurs cette sont font fait faire tout tous toutes autres
avenir histoire contexte enjeux introduction conclusion synthese présentation presentation rapport document note
evolution what with from that this their about more""".split())


def _names_series(indicator: str, text: str) -> bool:
    from birds.harness.tools.opendata import stats

    return stats.indicator_of(text, loose=True) == indicator


def parse_outline(
    raw: str, kind: str, words: str, lang: str = "fr", repairs: list[str] | None = None, cap: int | None = None,
    free: bool = False,
) -> Outline | None:
    """The plan the model wrote, validated: every field typed and capped, enums enforced, the counts bounded, the
    facts kept only when their figures are in the request. None when it is not a usable plan (fewer than 3 items)."""
    from birds.harness import crew_checks as cc

    repairs = repairs if repairs is not None else []
    obj = _json(raw)
    if not isinstance(obj, dict):
        return None
    rows = obj.get("slides") if isinstance(obj.get("slides"), list) else obj.get("sections")
    if not isinstance(rows, list):
        rows = next((v for v in obj.values() if isinstance(v, list) and v and isinstance(v[0], dict)), None)
    if not isinstance(rows, list):
        return None
    allowed = cc.allowed_figures(words)
    lo, hi = bounds(kind, words, free)
    if cap:
        hi, lo = min(hi, cap), min(lo, max(3, min(hi, cap) - 1))
    items: list[Item] = []
    seen: set[str] = set()
    used_queries: set[str] = set()
    used_series: set[tuple[str, str]] = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        title = _s(r.get("title"), 90)
        key = cc.fold(title)
        if not title or key in seen:
            continue
        seen.add(key)
        visual = str(r.get("visual") or "none").lower()
        visual = visual if visual in VISUALS else "none"
        data = str(r.get("data") or "none").lower()
        data = data if data in DATA else "none"
        layout = dsl.layout_of(r.get("layout")) or ""
        layout = layout if layout in LAYOUTS or (free and kind == "deck" and layout == "grid") else ""
        indicator = str(r.get("indicator") or "").lower()
        if indicator not in INDICATORS:
            from birds.harness.tools.opendata import stats

            indicator = stats.indicator_of(indicator, loose=True) if indicator else ""
            indicator = indicator if indicator in INDICATORS else ""
        series = (indicator, cc.fold(_s(r.get("places"), 80)))
        if data == "statistics" and indicator and series in used_series:
            data, indicator = "web", ""  # the same series twice: one chart, the other slide gets facts
            repairs.append(f"series repeated: {title[:30]}")
        if data == "statistics" and indicator:
            used_series.add(series)
        if data == "statistics" and not indicator:
            data = "web" if r.get("search") else "none"
            repairs.append(f"statistics without an indicator: {title[:30]}")
        elif data == "statistics" and not _names_series(indicator, f"{words} {title}"):
            # veto of a known false trigger: the only series at hand drawn off-subject (a population chart in a
            # deck on soft mobility); the slide gets facts from the web instead
            data, indicator = "web", ""
            repairs.append(f"series off-subject dropped: {title[:30]}")
        facts = []
        for f in r.get("facts") or []:
            f = _s(f, 200)
            if f and not cc.unsupported(f, allowed):
                facts.append(f)
            elif f:
                repairs.append("a planned fact with a figure not in the request dropped")
        if visual == "diagram":
            visual = "steps"  # a flow drawn by the canvas (steps); a timeline when the plan says so
        query = images.clean_query(_s(r.get("image_query"), 80))[:60]
        if (visual == "image" or layout.startswith("image")) and (
                not _picture_words(query) or cc.fold(query) in used_queries):  # fmt: skip
            # no concrete thing to show (« uniquement une photo », an echo of the instructions) or the picture of
            # another slide: no photo slot (a search on « Impact de la crise » only finds noise or nothing)
            repairs.append(f"photo slot dropped, no concrete query: {query[:30]!r}")
            query = ""
            visual = "none" if visual == "image" else visual
            layout = "" if layout.startswith("image") else layout
        if query:
            used_queries.add(cc.fold(query))
        if query and not images.variants(query):
            # « Paris bike cargo statistics »: a statistic is a chart (from real data) or key figures, never a photo
            visual = ("chart" if data in ("statistics", "request") else "kpi") if visual == "image" else visual
            layout = "" if layout.startswith("image") else layout
            repairs.append(f"photo of a statistic turned into a {visual}: {title[:30]}")
            query = ""
        if visual != "image" and not layout.startswith("image"):
            query = ""
        items.append(Item(title, _s(r.get("intent"), 200), layout, visual, query, data, indicator,
                          _s(r.get("places"), 80), _s(r.get("since"), 10), _s(r.get("search"), 120),
                          chart_type=str(r.get("chart_type") or "") if r.get("chart_type") in dsl.CHART_TYPES else "",
                          facts=facts[:4]))  # fmt: skip
    if len(items) < min(3, lo):
        return None
    if len(items) > hi:
        repairs.append(f"plan cut from {len(items)} to {hi} items")
        items = items[:hi]
    if len(items) < lo:
        repairs.append(f"plan of {len(items)} items (fewer than {lo})")
    title = _s(obj.get("title"), 110)
    cover = images.clean_query(_s(obj.get("cover_image"), 80))[:60]
    if cover and not images.variants(cover):
        cover = ""
    out = Outline(kind, title, _s(obj.get("subtitle"), 140), _s(obj.get("audience"), 120),
                  _s(obj.get("message"), 240), cover, items)  # fmt: skip
    if free:
        if isinstance(obj.get("style"), dict):
            out.style = {k: _s(v, 40) for k, v in obj["style"].items() if isinstance(v, str)}
        if kind == "doc" and isinstance(obj.get("pages"), dict):
            out.pages = {k: v for k, v in obj["pages"].items() if k in ("cover", "toc", "numbered") and
                         isinstance(v, bool)}  # fmt: skip
    return out


# ------------------------------------------------------------------ 3. writing one slide or section

WRITE = {
    "deck": {
        "fr": (
            "[Canevas] Présentation « {title} »{audience}. Message clé : {message}\n"
            "Écris uniquement la diapositive {i} sur {n} : « {stitle} ». Objectif : {intent}\n{facts}"
            "Format :\n# {stitle}\n- 3 à 5 points précis, 25 mots au plus chacun, jamais un point d'une autre diapositive : chacun porte un fait, un nom, un lieu, une "
            "date, un chiffre des faits ou un exemple concret, jamais une généralité ni une formule creuse\n{visual}"
            "Règles : rien d'autre que cette diapositive (pas d'introduction, pas de titre de présentation) ; "
            "n'invente aucun chiffre : seulement ceux des faits ci-dessus ou de la demande{cite}."
        ),
        "en": (
            '[Canvas] Deck "{title}"{audience}. Key message: {message}\n'
            'Write only slide {i} of {n}: "{stitle}". Goal: {intent}\n{facts}'
            "Format:\n# {stitle}\n- 3 to 5 precise points, 25 words at most each, never a point of another slide: each one carries a fact, a name, a place, a "
            "date, a figure of the facts or a concrete example, never a generality or an empty phrase\n{visual}"
            "Rules: nothing but this slide (no introduction, no deck title); invent no figure: only those of the "
            "facts above or of the request{cite}."
        ),
    },
    "doc": {
        "fr": (
            "[Canevas] Document « {title} »{audience}. À retenir : {message}\n"
            "Écris uniquement la section {i} sur {n} : « {stitle} ». Objectif : {intent}\n{facts}"
            "Format :\n# {stitle}\n2 à 4 paragraphes de 3 à 5 phrases : des faits précis (noms, lieux, dates, chiffres des "
            "faits), des exemples, leurs conséquences ; une liste (- point) si elle aide ; ni généralités ni "
            "conclusion creuse.\n{visual}"
            "Règles : rien d'autre que cette section ; n'invente aucun chiffre ni aucun nom : seulement ceux des "
            "faits ci-dessus ou de la demande{cite}."
        ),
        "en": (
            '[Canvas] Document "{title}"{audience}. To remember: {message}\n'
            'Write only section {i} of {n}: "{stitle}". Goal: {intent}\n{facts}'
            "Format:\n# {stitle}\n2 to 4 paragraphs of 3 to 5 sentences: precise facts (names, places, dates, figures of "
            "the facts), examples, their consequences; a list (- point) if it helps; no generalities, no empty "
            "conclusion.\n{visual}"
            "Rules: nothing but this section; invent no figure and no name: only those of the facts above or of "
            "the request{cite}."
        ),
    },
}
VISUAL_HINT = {
    "fr": {
        "kpi": "Puis les chiffres clés, pris dans les faits ou la demande :\n::: kpi\n<chiffre> | <ce qu'il mesure>\n:::\n",
        "chart_request": 'Puis le graphique des chiffres de la demande :\n::: chart type=bar unit="<unité>"\n<libellé>: <nombre>\n:::\n',
        "chart_data": "Bird place la courbe officielle sous ces points : ne la décris pas, donne les valeurs exactes des faits et ce qu'elles signifient.\n",
        "timeline": "Puis une frise, avec les dates des faits, sur ce modèle (un autre sujet) :\n::: timeline\nJanvier : lancement du pilote\nJuin : premier bilan\n:::\n",
        "steps": "Puis les étapes, sur ce modèle (un autre sujet) :\n::: steps\nCadrer : objectifs, équipe, calendrier\nTester : un pilote de six semaines\n:::\n",
        "compare": "Puis la comparaison : les deux titres, puis une ligne par point, sur ce modèle (un autre sujet) :\n::: compare\nTélétravail | Bureau\nPas de trajet quotidien | Échanges spontanés\n:::\n",
        "cards": "Puis des cartes, un nom puis sa description, sur ce modèle (un autre sujet) :\n::: cards\nAccueil : un référent pour chaque arrivée\nSuivi : un point d'étape à trois mois\n:::\n",
        "quote": "Puis une citation tirée des faits, avec son auteur :\n> « citation » — auteur\n",
        "table": "Puis un tableau :\n| <colonne> | <colonne> |\n| <valeur> | <valeur> |\n",
        "image": "Une photo est placée à côté du texte par Bird : 3 ou 4 points précis.\n",
    },
    "en": {
        "kpi": "Then the key figures, taken from the facts or the request:\n::: kpi\n<figure> | <what it measures>\n:::\n",
        "chart_request": 'Then the chart of the request\'s figures:\n::: chart type=bar unit="<unit>"\n<label>: <number>\n:::\n',
        "chart_data": "Bird places the official curve under these points: do not describe it, give the exact values of the facts and what they mean.\n",
        "timeline": "Then a timeline, with the dates of the facts, on this model (another subject):\n::: timeline\nJanuary: pilot launched\nJune: first review\n:::\n",
        "steps": "Then the steps, on this model (another subject):\n::: steps\nFrame: goals, team, schedule\nTest: a six-week pilot\n:::\n",
        "compare": "Then the comparison: the two titles, then one line per point, on this model (another subject):\n::: compare\nRemote work | Office\nNo daily commute | Spontaneous exchanges\n:::\n",
        "cards": "Then cards, a name then its description, on this model (another subject):\n::: cards\nWelcome: a buddy for every newcomer\nFollow-up: a check-in after three months\n:::\n",
        "quote": 'Then a quotation from the facts, with its author:\n> "quotation" — author\n',
        "table": "Then a table:\n| <column> | <column> |\n| <value> | <value> |\n",
        "image": "A photo is placed beside the text by Bird: 3 or 4 precise points.\n",
    },
}  # fmt: skip


# a deep document (Faucon and beyond): each section developed, with what a reader can use
WRITE_DEEP = {
    "fr": (
        "[Canevas] Document « {title} »{audience}. À retenir : {message}\n"
        "Écris uniquement la section {i} sur {n} : « {stitle} ». Objectif : {intent}\n"
        "Les autres sections traitent : {others}. Ne les répète pas.\n{facts}"
        "Format :\n# {stitle}\n3 à 5 paragraphes de 3 à 6 phrases, développés : commence par l'idée principale de la "
        "section ; appuie chaque affirmation sur un fait précis (nom, lieu, date, chiffre des faits) ; donne au "
        "moins un exemple concret ; explique les causes et les conséquences pour le lecteur ; utilise tous les "
        "faits fournis qui servent la section. Un tableau quand au moins trois éléments se comparent ; une liste "
        "(- point) pour des étapes ou des options ; un sous-titre (## …) si la section a deux volets. Ni "
        "généralités, ni phrase d'annonce, ni conclusion creuse.\n{visual}"
        "Règles : rien d'autre que cette section ; n'invente aucun chiffre ni aucun nom : seulement ceux des "
        "faits ci-dessus ou de la demande ; si un fait manque, dis ce qu'il faudrait vérifier plutôt que de "
        "l'inventer{cite}."
    ),
    "en": (
        '[Canvas] Document "{title}"{audience}. To remember: {message}\n'
        'Write only section {i} of {n}: "{stitle}". Goal: {intent}\n'
        "The other sections cover: {others}. Do not repeat them.\n{facts}"
        "Format:\n# {stitle}\n3 to 5 developed paragraphs of 3 to 6 sentences: open with the section's main idea; "
        "back every claim with a precise fact (name, place, date, figure of the facts); give at least one concrete "
        "example; explain causes and what follows for the reader; use every fact provided that serves the section. "
        "A table when at least three items compare; a list (- point) for steps or options; a sub-heading (## …) if "
        "the section has two sides. No generalities, no announcing sentence, no empty conclusion.\n{visual}"
        "Rules: nothing but this section; invent no figure and no name: only those of the facts above or of the "
        "request; if a fact is missing, say what should be checked rather than inventing it{cite}."
    ),
}

_CITE_RULE = {"fr": "; cite la source d'un fait par son numéro entre crochets, par exemple [2]",
              "en": "; cite a fact's source by its number in brackets, for example [2]"}

# Keep the compact model's WRITE and VISUAL_HINT contract intact. The free canvas can
# compose prose, lists and visuals together, including on slides with a photograph.
FREE_SLIDE_WRITE = {
    "fr": (
        "[Canevas] Présentation « {title} »{audience}. Message clé : {message}\n"
        "Écris uniquement la diapositive {i} sur {n} : « {stitle} ». Objectif : {intent}\n{facts}"
        "Format :\n# {stitle}\n"
        "Développe l'idée sur la diapositive elle-même. Donne les faits précis qui l'étayent et explique "
        "ce qu'ils changent pour le public. Ajoute un exemple concret quand il éclaire le sujet. "
        "Adapte la forme et la longueur au contenu (phrases, liste avec tirets, visuel). "
        "Évite les généralités et les redites avec les autres diapositives.\n{visual}"
        "N'invente aucun fait. Utilise uniquement les chiffres des faits ou de la demande{cite}."
    ),
    "en": (
        '[Canvas] Deck "{title}"{audience}. Key message: {message}\n'
        'Write only slide {i} of {n}: "{stitle}". Goal: {intent}\n{facts}'
        "Format:\n# {stitle}\n"
        "Develop the idea on the slide itself. Give the specific facts that support it and explain "
        "why they matter to the audience. Add a concrete example when it clarifies the subject. "
        "Adapt the format and length to the content (sentences, a list with dashes, a visual). "
        "Avoid generic claims and repeating other slides.\n{visual}"
        "Invent no facts. Use only figures from the facts or the request{cite}."
    ),
}
FREE_SLIDE_IMAGE = {
    "fr": "Bird place la photo à côté du texte. Ajoute le contexte que l'image seule ne donne pas.\n",
    "en": "Bird places the photo beside the text. Add context the image alone cannot convey.\n",
}
FREE_SLIDE_PRIORITY = {
    "fr": "Réserve les notes aux compléments pour l'orateur. Les choix de l'utilisateur sur la forme, "
          "le niveau de détail et les notes sont prioritaires.",
    "en": "Reserve notes for extra speaking points. The user's choices on format, level of detail "
          "and notes take priority.",
}


@dataclass
class Fact:
    text: str
    n: int = 0  # the source number (0: the request itself)


@dataclass
class Gathered:
    facts: list[Fact] = field(default_factory=list)
    chart: dict | None = None  # a chart part built from get_statistics' series
    media: dict | None = None  # the browser entry of the picture found (images.to_entry)
    image_tried: bool = False
    error: str = ""


def write_message(o: Outline, i: int, words: str, lang: str, got: Gathered, lead: str = "", deep: bool = False,
                  max_facts: int = MAX_FACTS + 2, free: bool = False) -> str:  # fmt: skip
    """``lead``: the subject sheet's lines for this slide (grounding.note), right after the request so that the
    prefix the slides share stays cached."""
    lg = "en" if lang == "en" else "fr"
    it = o.items[i]
    fr = lg == "fr"
    facts = [(f.n, f.text) for f in got.facts] + [(0, f) for f in it.facts]
    lines = ""
    if facts:
        head = "Faits à utiliser :\n" if fr else "Facts to use:\n"
        lines = head + "".join(f"{'[' + str(n) + '] ' if n else '- '}{t}\n" for n, t in facts[:max_facts])
    visual = it.visual
    if visual == "chart":
        visual = "chart_data" if got.chart else ("chart_request" if it.data == "request" else "kpi" if facts else "")
    if visual in (("kpi", "chart_request") if free else ("kpi",)) and not any(re.search(r"\d", t) for _, t in facts) \
            and not re.search(r"\d", words):  # fmt: skip
        # key figures, or (free canvas) a chart of the request's figures, with no figure to show: points only, never
        # invented numbers (live 10/12/2026 on the 35B: « Capacité installée: <nombre> » copied from the hint). The
        # 4B prompt keeps its chart request byte for byte (canvas_4b_fingerprint); its slots are scrubbed on output
        visual = ""
    if visual == "image" and not got.media:
        visual = ""
    hint = (
        VISUAL_HINT[lg].get(visual, "")
        if o.kind == "deck" or visual in ("table", "chart_request", "chart_data", "timeline", "steps", "compare")
        else ""
    )
    if visual == "chart_request" and it.chart_type in dsl.CHART_TYPES:
        hint = hint.replace("type=bar", f"type={it.chart_type}")  # the planner's choice (checked by chartsense)
    cite = _CITE_RULE[lg] if any(n for n, _ in facts) or re.search(r"^\[\d+\]", lead, re.M) else ""
    aud = (f" pour {o.audience}" if fr else f" for {o.audience}") if o.audience else ""
    intent = it.intent or it.title
    if it.ideas:  # what the plan wanted to say without a source: an intention, to check or to leave out
        intent += (" (pistes non vérifiées, à ne pas présenter comme des faits : " if fr else
                   " (unverified leads, never to be written as facts: ") + "; ".join(it.ideas[:2]) + ")"  # fmt: skip
    spec = WRITE[o.kind][lg]
    if free and o.kind == "deck":
        spec = FREE_SLIDE_WRITE[lg]
        if visual == "image":
            hint = FREE_SLIDE_IMAGE[lg]
    if deep and o.kind == "doc":
        others = "; ".join(x.title for j, x in enumerate(o.items) if j != i)[:400]
        spec = WRITE_DEEP[lg].replace("{others}", others.replace("{", "(").replace("}", ")"))
    body = spec.format(title=o.title, audience=aud, message=o.message or o.title, i=i + 1,
                       n=len(o.items), stitle=it.title, intent=intent, facts=lines,
                       visual=hint, cite=cite)  # fmt: skip
    if free:  # the free canvas (birds/canvas/free.py): the composition, the speaker notes, the richer parts
        from . import free as freecanvas

        body += "\n" + freecanvas.write_note(o.kind, lang)
        if o.kind == "deck" and it.layout == "grid":
            body += ("\nCette diapositive : compose-la sur la grille ({grid})." if fr else
                     "\nThis slide: compose it on the grid ({grid}).")  # fmt: skip
        if o.kind == "deck":
            body += "\n" + FREE_SLIDE_PRIORITY[lg]
    return (("Demande de l'utilisateur : « " if fr else "The user's request: \"") + words.strip()[:1200]
            + (" »\n\n" if fr else "\"\n\n") + (lead + "\n" if lead else "") + body)  # fmt: skip


def read_block(text: str, o: Outline, i: int, lang: str, repairs: list[str], free: bool = False) -> dict:
    """The slide or section the model wrote, as one block with the planned title (never fails: possibly empty)."""
    it = o.items[i]
    _, content, _ = dsl.split_answer(text)
    content = re.sub(r"(?m)^\s*---\s*$", "", content)  # a front matter or a slide separator: not ours here
    if not re.search(r"(?m)^\s{0,3}#{1,3}\s", content):
        content = f"# {it.title}\n" + content
    doc = dsl.parse(content, o.kind, lang, repairs, free=free)  # a worker thread: the turn's flag said here
    blocks = doc.get("blocks") or []
    parts: list[dict] = []
    for k, b in enumerate(blocks if o.kind == "doc" else blocks[:1]):
        # a document section written with sub-headings (# Titre / ## Volet A / ## Volet B) parses as several
        # blocks: every one is kept, each later title as a sub-heading (before 09/12/2026 the third and later
        # ones were dropped without a word)
        title = str(b.get("title") or "").strip()
        if k and title and title.lower() != it.title.strip().lower() and (b.get("parts") or []):
            parts.append({"t": "heading", "text": title[: dsl.MAX_TITLE], "level": 3})
        parts += b.get("parts") or []
    if len(blocks) > 1 and o.kind == "deck":
        repairs.append(f"slide {i + 1}: {len(blocks) - 1} extra block(s) dropped")
    block = {"id": f"b{i + 1}", "title": it.title, "parts": parts[: dsl.MAX_PARTS], "notes": ""}
    if it.layout:
        block["layout"] = it.layout
    if free and blocks:  # the free canvas: the speaker notes and a slide composed on the grid (free.settle checks it)
        block["notes"] = str(blocks[0].get("notes") or "")[: dsl.MAX_TEXT]
        if o.kind == "deck" and (blocks[0].get("layout") == "grid" or any(p.get("box") for p in block["parts"])):
            block["layout"] = "grid"
        elif o.kind == "doc" and blocks[0].get("layout") == "columns":
            block["layout"] = "columns"
    if doc.get("footnotes"):
        block["_notes"] = doc["footnotes"]
    return block


# ------------------------------------------------------------------ 3 bis. the review (the model re-reads the whole)

REVIEW_TOKENS = 260
REVIEW_MAX = 3  # slides or sections written again after the review, at most
REVIEW_MIN_S = 45.0  # the review runs only with this much of the pipeline's budget left
REVIEW_KEEP = 0.6  # a rewrite lighter than this share of the first version is not kept
REVIEW_BLOCK_CHARS = 700
REDO_NOTE = {
    "fr": ("\n\nCette partie a déjà été rédigée une fois, puis relue. Défaut à corriger : {problem}\n"
           "Réécris-la entièrement, complète, en corrigeant ce défaut et en gardant ce qui était juste."),
    "en": ("\n\nThis part was already written once, then re-read. Defect to fix: {problem}\n"
           "Write it again in full, complete, fixing this defect and keeping what was right."),
}
_REVIEW_GUIDE = {
    "fr": (
        "[Relecture] Tu relis {what} que Bird vient de rédiger, contre la demande de la personne, avant qu'il soit "
        'montré. Réponds en JSON : {{"verdict": "ok" | "revise", "parts": [{{"n": numéro, "problem": "…"}}]}}.\n'
        "Signale une partie seulement pour un défaut précis : elle est vide ou s'arrête au milieu d'une phrase ; "
        "elle ne traite pas ce que son titre annonce ; elle répète une autre partie ; elle est trop mince pour ce "
        "que la demande attend (une ou deux phrases là où il faut développer) ; elle contredit une autre partie ou "
        "la demande. Jamais pour le style. Trois parties au plus, les plus importantes. « problem » : une phrase "
        'précise qui dit quoi corriger. Si tout convient : {{"verdict":"ok","parts":[]}}.'
    ),
    "en": (
        "[Review] You re-read {what} Bird has just written, against the person's request, before it is shown. "
        'Answer in JSON: {{"verdict": "ok" | "revise", "parts": [{{"n": number, "problem": "…"}}]}}.\n'
        "Flag a part only for a precise defect: it is empty or stops in the middle of a sentence; it does not deal "
        "with what its title announces; it repeats another part; it is too thin for what the request expects (one "
        "or two sentences where it must be developed); it contradicts another part or the request. Never for "
        'style. Three parts at most, the most important. "problem": one precise sentence saying what to fix. If '
        'everything is fine: {{"verdict":"ok","parts":[]}}.'
    ),
}


def review_schema(n: int) -> dict:
    return {
        "type": "object",
        "properties": {
            "verdict": {"type": "string", "enum": ["ok", "revise"]},
            "parts": {
                "type": "array",
                "maxItems": REVIEW_MAX,
                "items": {
                    "type": "object",
                    "properties": {"n": {"type": "integer", "minimum": 1, "maximum": n},
                                   "problem": {"type": "string", "maxLength": 200}},
                    "required": ["n", "problem"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["verdict", "parts"],
        "additionalProperties": False,
    }  # fmt: skip


def review_message(o: Outline, doc: dict, words: str, lang: str, chars: int = REVIEW_BLOCK_CHARS) -> str:
    fr = lang != "en"
    what = (("le diaporama" if fr else "the deck") if o.kind == "deck" else ("le document" if fr else "the document"))
    unit = ("Diapositive" if fr else "Slide") if o.kind == "deck" else "Section"
    parts = []
    for i, b in enumerate(doc.get("blocks") or []):
        body = dsl.block_dsl(b, ids=False).strip()
        if len(body) > chars:
            body = body[: chars * 2 // 3] + " […] " + body[-chars // 3 :]
        parts.append(f"--- {unit} {i + 1} ---\n{body or ('(vide)' if fr else '(empty)')}")
    return (_REVIEW_GUIDE["fr" if fr else "en"].format(what=what) + "\n\n"
            + ("Demande de la personne : « " if fr else "The person's request: \"") + words.strip()[:1200]
            + (" »\n\n" if fr else "\"\n\n") + "\n\n".join(parts))  # fmt: skip


def review_parse(obj, n: int) -> list[tuple[int, str]]:
    """[(index, problem)] the review asks to write again: valid part numbers, a problem really named, once each."""
    if not isinstance(obj, dict) or obj.get("verdict") != "revise" or not isinstance(obj.get("parts"), list):
        return []
    out: list[tuple[int, str]] = []
    for x in obj["parts"]:
        if not isinstance(x, dict) or isinstance(x.get("n"), bool) or not isinstance(x.get("n"), int):
            continue
        i, why = x["n"] - 1, " ".join(str(x.get("problem") or "").split())[:200]
        if 0 <= i < n and len(why) >= 8 and i not in {j for j, _ in out}:
            out.append((i, why))
    return out[:REVIEW_MAX]


def _weight(block: dict) -> int:
    """How much a block says: the characters of its DSL without the title line."""
    return len(dsl.block_dsl({**block, "title": ""}, ids=False).strip())


# ------------------------------------------------------------------ 4. the checks (code, no model)


def _part_texts(p: dict) -> list[str]:
    out = [str(p.get(k) or "") for k in ("text", "by")]
    for it in p.get("items") or []:
        out += [str(v) for v in (it.values() if isinstance(it, dict) else [it])]
    return out


def check_figures(block: dict, allowed: set[float], kind: str) -> int:
    """Drop every point, sentence, key figure or row whose figure is not in ``allowed``; returns how many."""
    from birds.harness import crew_checks as cc

    dropped = 0
    keep_parts = []
    for p in block.get("parts") or []:
        t = p.get("t")
        if t == "list":
            items = [x for x in p.get("items") or [] if not cc.unsupported(_CITE.sub(" ", x), allowed)]
            dropped += len(p.get("items") or []) - len(items)
            if not items:
                continue
            p["items"] = items
        elif t in ("text", "callout", "quote"):
            sents = re.split(r"(?<=[.!?])\s+", p.get("text") or "")
            kept = [s for s in sents if not cc.unsupported(_CITE.sub(" ", s), allowed)]
            dropped += len(sents) - len(kept)
            if not kept:
                continue
            p["text"] = " ".join(kept)
        elif t in ("kpi", "timeline", "steps", "cards"):
            items = [
                x for x in p.get("items") or [] if not cc.unsupported(" ".join(str(v) for v in x.values()), allowed)
            ]
            dropped += len(p.get("items") or []) - len(items)
            if not items:
                continue
            p["items"] = items
        elif t == "compare":
            for col in p.get("columns") or []:
                before = len(col.get("items") or [])
                col["items"] = [x for x in col.get("items") or [] if not cc.unsupported(x, allowed)]
                dropped += before - len(col["items"])
        elif t == "table":
            rows = p.get("rows") or []
            kept = rows[:1] + [r for r in rows[1:] if not cc.unsupported(" ".join(r), allowed)]
            dropped += len(rows) - len(kept)
            if len(kept) < 2:
                continue
            p["rows"] = kept
        elif t == "chart" and p.get("origin") not in dsl.CHART_ORIGINS:
            # a chart the model wrote, whatever source it typed: every value must be given (only the harness sets
            # ``origin``, for the series it fetched itself)
            vals = [v for r in p.get("rows") or [] for v in r[1:] if isinstance(v, int | float)]
            if any(not cc.supported(float(v), allowed) for v in vals if abs(v) >= 13 or not float(v).is_integer()):
                dropped += 1
                continue
        keep_parts.append(p)
    block["parts"] = keep_parts
    return dropped


_ANNOUNCE = re.compile(r"^\s*(?:graphiques?|courbes?|charts?|graphs?|figures?)\b[^.]{0,90}$", re.I)
_NOTE = re.compile(r"\[(?!\^?\d{1,2}\])[^\[\]\n]{3,}\]|<[^<>\n]{2,40}>")


def _clean(text: str) -> str:
    from . import placeholders

    # a field that is all one « <…> »: the net decides (placeholders.unwrap). « <Grandes entreprises> », a card's
    # name in chevrons (the owner's CSRD screenshot), keeps its words; « <étape> », a slot of the format, goes
    s, what = placeholders.unwrap(text)
    if what:
        text = s
    # a slot inside a sentence (« ancien chef de projet chez <entreprise>. »): the whole sentence goes, never the
    # slot alone (live 10/12/2026: « chez . » shipped)
    text = placeholders.drop_inner(text)
    return re.sub(r"\s{2,}", " ", _NOTE.sub(" ", text)).strip(" :–—-")


def scrub(block: dict) -> int:
    """The model's notation never reaches the page: « [Graphique des données officielles : …] », « <étape> »,
    « <date> » (template words copied) are removed; a point or a step left empty goes. Returns how many."""
    n = 0
    keep = []
    for p in block.get("parts") or []:
        if p.get("t") in ("text", "callout", "quote") and _NOTE.search(p.get("text") or ""):
            p["text"] = _clean(p["text"])
            n += 1
            if not p["text"]:
                continue
        items = p.get("items")
        if isinstance(items, list):
            out = []
            for x in items:
                if isinstance(x, str):
                    y = _clean(x) if _NOTE.search(x) else x
                    if p.get("t") == "list" and _ANNOUNCE.match(y) and any(q.get("t") == "chart" for q in
                                                                           block.get("parts") or []):  # fmt: skip
                        y = ""  # « Graphique montrant la tendance » beside the chart itself: says nothing
                    n += y != x
                    if y:
                        out.append(y)
                elif isinstance(x, dict):
                    y = {k: (_clean(v) if isinstance(v, str) and _NOTE.search(v) else v) for k, v in x.items()}
                    n += y != x
                    if any(isinstance(v, str) and v for v in y.values()):
                        out.append(y)
            p["items"] = out
            if not out and p.get("t") in ("list", "kpi", "timeline", "steps", "cards"):
                continue
        keep.append(p)
    block["parts"] = keep
    return n


def dedupe_visual(block: dict) -> int:
    """A slide that says the same thing twice (a list AND a timeline or steps of the same items, seen live: two
    « Les Origines du Train de Nuit » slides once split): the list goes, the visual stays. Returns 1 if dropped."""
    from birds.harness import crew_checks as cc

    parts = block.get("parts") or []
    vis = [p for p in parts if p.get("t") in ("timeline", "steps", "cards", "kpi")]
    lists = [p for p in parts if p.get("t") == "list"]
    if not vis or not lists:
        return 0
    seen = cc.fold(" ".join(str(v) for p in vis for x in p.get("items") or [] for v in
                            (x.values() if isinstance(x, dict) else [x])))  # fmt: skip
    for lp in lists:
        items = lp.get("items") or []
        same = sum(1 for x in items if (w := [y for y in cc.fold(_CITE.sub(" ", x)).split() if len(y) >= 4])
                   and sum(y in seen for y in w) >= 0.6 * len(w))  # fmt: skip
        if items and same >= 0.6 * len(items):
            block["parts"] = [p for p in parts if p is not lp]
            return 1
    return 0


def balance(block: dict, kind: str) -> int:
    """No wall of text: at most MAX_POINTS points of POINT_CHARS characters on a slide. Returns how many cuts."""
    cuts = 0
    for p in block.get("parts") or []:
        if p.get("t") == "list":
            items = p.get("items") or []
            if len(items) > MAX_POINTS[kind]:
                p["items"] = items[: MAX_POINTS[kind]]
                cuts += 1
            if kind == "deck":
                for k, x in enumerate(p["items"]):
                    if len(x) > POINT_CHARS:
                        cut = x[:POINT_CHARS].rsplit(" ", 1)[0].rstrip(",;:") + "…"
                        p["items"][k] = cut
                        cuts += 1
        elif p.get("t") == "text" and kind == "deck" and len(p.get("text") or "") > 320:
            sents = re.split(r"(?<=[.!?])\s+", p["text"])
            p["text"] = " ".join(sents[:2])
            cuts += 1
    return cuts


# the prompt's own instructions written back as content (seen live 04/12/2026: an « Étapes » slide reading « citer la
# source par son numéro entre crochets », « ne mettre que des faits du texte fourni »): the shapes of an instruction
_INSTRUCTION = re.compile(
    r"\b(?:cite[rz]?\s+(?:la|les|une|ses|leur)\s+sources?|cite\s+(?:the|a|its)\s+sources?|entre\s+crochets|in\s+brackets|"
    r"par\s+(?:son|leur)\s+num[ée]ro|by\s+(?:its|their)\s+number|texte\s+fourni|(?:provided|given)\s+text|"
    r"ne\s+(?:mets?|mettre|mettez|garde[rz]?|donne[rz]?|[ée]cri[st]?|[ée]crire)\s+(?:que|rien)|n['’]invente[rz]?|"
    r"invent\s+no|only\s+(?:use\s+)?(?:the\s+)?facts|faits\s+(?:ci-dessus|fournis)|"
    r"facts\s+(?:above|provided)|r[èe]gles?\s*:|rules?\s*:|format\s*:)",
    re.I,
)


def _grams(text: str, n: int = 3) -> set[tuple[str, ...]]:
    from birds.harness import crew_checks as cc

    w = re.findall(r"[a-z0-9']{2,}", cc.fold(text))
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def prompt_grams(lang: str, *, free_deck: bool = False) -> set[tuple[str, ...]]:
    """The word triples of the write prompts and their hints (placeholders out): what an echo shares with them."""
    lg = "en" if lang == "en" else "fr"
    text = " ".join([WRITE["deck"][lg], WRITE["doc"][lg], *VISUAL_HINT[lg].values(), _CITE_RULE[lg]])
    if free_deck:
        text = " ".join((text, FREE_SLIDE_WRITE[lg], FREE_SLIDE_IMAGE[lg], FREE_SLIDE_PRIORITY[lg]))
    return _grams(re.sub(r"\{[^{}]*\}|<[^<>]*>", " ", text))


class Own:
    """The user's own words (the request, the notes pasted after « à partir de ce texte : », earlier messages) and
    the plan's intents, as word triples: a line found there is content the person gave, never an echo."""

    def __init__(self, text: str = "", intents: set[str] | None = None):
        from birds.harness import crew_checks as cc

        self.grams = _grams(text)
        self.folded = " ".join(re.findall(r"[a-z0-9']+", cc.fold(text)))
        self.intent_grams = set().union(*[_grams(x) for x in intents or ()]) if intents else set()


def is_echo(text: str, intents: set[str], grams: set[tuple[str, ...]], own: Own | None = None) -> bool:
    """A line that repeats the instructions: three words in a row of the prompt, twice, or a plan's intent word for
    word (« montrer l'appartenance au bassin de la Loire »: what to do, not a fact). The shape of an instruction
    (« cite la source… », « Règles : ») is only a hint: it counts with one triple of the prompt or of a plan intent
    beside it, and never on a line the person wrote themselves (« Règles : chaque joueur reçoit 7 cartes » in the
    notes of a game deck, « Respectez la loi : ne donnez rien sans reçu » in their text)."""
    from birds.harness import crew_checks as cc

    bare = _CITE.sub(" ", str(text or ""))
    folded = cc.fold(bare).strip(" .:;-")
    g = _grams(bare)
    if own is not None and folded:
        words = " ".join(re.findall(r"[a-z0-9']+", folded))
        if (words.count(" ") >= 2 and words in own.folded) or (g and len(g & own.grams) >= 0.6 * len(g)):
            return False  # the person's own text
    if folded in intents:
        return True
    hit = len(g & grams)
    if hit >= 2 and hit >= 0.4 * max(1, len(g)):
        return True
    plan = len(g & own.intent_grams) if own is not None else 0
    if plan >= 2 and plan >= 0.6 * len(g):
        return True  # a plan intent, reworded a little
    return bool(_INSTRUCTION.search(bare)) and (hit >= 1 or plan >= 1)


def drop_echo(block: dict, intents: set[str], grams: set[tuple[str, ...]], own: Own | None = None) -> int:
    """Every item, point or sentence that echoes the instructions goes (a safety net: logged as a repair)."""
    n = 0
    keep = []
    for p in block.get("parts") or []:
        t = p.get("t")
        if t in ("text", "callout", "quote"):
            sents = re.split(r"(?<=[.!?])\s+", p.get("text") or "")
            kept = [x for x in sents if not is_echo(x, intents, grams, own)]
            n += len(sents) - len(kept)
            if not " ".join(kept).strip():
                continue
            p["text"] = " ".join(kept)
        elif isinstance(p.get("items"), list) and t != "chart":
            items = p["items"]
            kept = [x for x in items if not is_echo(" ".join(str(v) for v in (x.values() if isinstance(x, dict)
                                                                             else [x])), intents, grams, own)]  # fmt: skip
            n += len(items) - len(kept)
            if not kept:
                continue
            p["items"] = kept
        elif t == "compare":
            for col in p.get("columns") or []:
                before = len(col.get("items") or [])
                col["items"] = [x for x in col.get("items") or [] if not is_echo(x, intents, grams, own)]
                n += before - len(col["items"])
        keep.append(p)
    block["parts"] = keep
    return n


_STOP = set("""les des une est sont elle elles ils qui que dont pour par sur dans avec aux the and for are its
this that with from""".split())


def _content(text: str) -> set[str]:
    from birds.harness import crew_checks as cc

    bare = cc.fold(_CITE.sub(" ", str(text or "")))
    # every figure counts, short ones too (« 7 % » and « 9 % » are two facts): « #7 », « #7.3 »
    nums = {"#" + n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", bare)}
    return {w for w in re.findall(r"[a-z][a-z0-9]{2,}", bare) if w not in _STOP} | nums


def _same_point(a: set[str], b: set[str]) -> bool:
    """The same fact: most content words shared, and no figure of one that the other lacks (« 1 895 k€ de chiffre
    d'affaires » is new beside « le chiffre d'affaires passe de 412 à 530 k€ », « 7 % en 2023 » beside « 9 % »)."""
    na, nb = {w for w in a if w[:1] == "#"}, {w for w in b if w[:1] == "#"}
    if na != nb:  # other figures: another fact, unless one point is the other one minus a detail
        small, big = (a, b) if len(a) <= len(b) else (b, a)
        ns, nbig = (na, nb) if small is a else (nb, na)
        return ns <= nbig and len(small) >= 3 and len(small & big) >= 0.9 * len(small)
    return len(a) >= 2 and len(b) >= 2 and len(a & b) >= 0.7 * min(len(a), len(b))


# a slide that sums up on purpose (« À retenir », « Conclusion », « Key takeaways »): its repeats are its job. A hint
# beside the plan's own « closing » layout, never the only signal
_RECAP = re.compile(r"^\s*(?:conclusions?|en conclusion|pour conclure|[àa] retenir|ce qu'il faut retenir|en r[ée]sum[ée]|"
                    r"r[ée]sum[ée]|synth[èe]se|r[ée]cap\w*|bilan|en bref|l'essentiel|key takeaways?|takeaways?|"
                    r"summary|in summary|wrap[- ]up|to remember|recap\w*)\b", re.I)  # fmt: skip


def is_recap(b: dict) -> bool:
    return b.get("layout") == "closing" or b.get("role") == "recap" or bool(_RECAP.match(str(b.get("title") or "")))


def merge_thin(doc: dict) -> int:
    """A slide left with one researched point and nothing else (« PAYS / Pays : France [1] », seen in the review of
    04/12/2026: a thin card gave three one-line slides) joins its neighbour's list: the previous slide's, else the
    next one's, when it has room. A one-point slide the model wrote as a statement (no citation), a picture found,
    a recap or a chart keeps its own slide. Returns how many slides were merged."""
    blocks = doc.get("blocks") or []
    merged = 0

    def lone(b: dict) -> str | None:
        if is_recap(b) or b.get("role") or b.get("layout") in ("section", "statement", "quote"):
            return None
        body = [p for p in b.get("parts") or [] if not (p.get("t") == "image" and not p.get("media"))]
        if len(body) != 1 or body[0].get("t") != "list" or len(body[0].get("items") or []) != 1:
            return None
        x = body[0]["items"][0]
        return x if isinstance(x, str) and _CITE.search(x) else None

    def room(b: dict) -> dict | None:  # a plain list slide only: a point never lands beside a chart or key figures
        if is_recap(b) or b.get("role") or lone(b) is not None or b.get("layout") in ("statement", "quote") or \
                any(p.get("t") not in ("list", "text", "image")
                                                                      for p in b.get("parts") or []):  # fmt: skip
            return None
        return next((p for p in b.get("parts") or [] if p.get("t") == "list" and not p.get("ordered") and
                     len(p.get("items") or []) < MAX_POINTS["deck"]), None)  # fmt: skip

    i = 0
    while i < len(blocks):
        x = lone(blocks[i])
        to = None
        if x is not None:
            to = (room(blocks[i - 1]) if i > 0 else None) or (room(blocks[i + 1]) if i + 1 < len(blocks) else None)
        if to is not None:
            to["items"].append(x)
            blocks.pop(i)
            merged += 1
            continue
        i += 1
    return merged


def _is_own(p: dict, j: int, own: Own) -> bool:
    from birds.harness import crew_checks as cc

    x = p["items"][j]
    text = " ".join(str(v) for v in (x.values() if isinstance(x, dict) else [x]))
    words = " ".join(re.findall(r"[a-z0-9']+", cc.fold(_CITE.sub(" ", text))))
    g = _grams(text)
    return words.count(" ") >= 2 and (words in own.folded or (bool(g) and len(g & own.grams) >= 0.6 * len(g)))


def dedupe_across(doc: dict, own: Own | None = None) -> int:
    """A fact is said once in a deck (seen live: the same five facts on eight slides of ten). The points, cards,
    steps and key figures that say the same thing (folded content words, overlap ≥ 0.7, the same figures) are one
    fact: it stays on the slide whose title speaks of it most (« Elle est située dans… » on « Situation »), the
    first one on a tie, and goes everywhere else. Returns how many were removed."""
    occ = []  # (block index, part, item, words)
    for bi, b in enumerate(doc.get("blocks") or []):
        if is_recap(b):  # a recap repeats on purpose: never emptied, and never the reason another slide loses a point
            continue
        for p in b.get("parts") or []:
            if p.get("t") in ("list", "steps", "cards", "kpi") and isinstance(p.get("items"), list):
                for j, x in enumerate(p["items"]):
                    occ.append((bi, p, j, _content(" ".join(str(v) for v in (x.values() if isinstance(x, dict)
                                                                                 else [x])))))  # fmt: skip
    groups: list[list[int]] = []
    for k, (_, _, _, w) in enumerate(occ):
        g = next((g for g in groups if _same_point(w, occ[g[0]][3])), None) if len(w) >= 2 else None
        if g is None:
            groups.append([k])
        else:
            g.append(k)
    blocks = doc.get("blocks") or []

    def stems(text: str) -> set[str]:
        return {w[:4] for w in _content(text)}

    drop: set[int] = set()
    for g in groups:
        if len(g) < 2:
            continue
        best = max(g, key=lambda k: (len(stems(blocks[occ[k][0]].get("title") or "") & {w[:4] for w in occ[k][3]}),
                                     len(occ[k][3]), -k))  # fmt: skip  (on a tie, the fuller point stays)
        drop |= {k for k in g if k != best}
    if own is not None:  # the person's own notes said it twice: theirs to cut, not ours
        drop = {k for k in drop if not _is_own(occ[k][1], occ[k][2], own)}
    if not drop:
        return 0
    gone = {(id(occ[k][1]), occ[k][2]) for k in drop}
    for b in blocks:
        for p in b.get("parts") or []:
            if p.get("t") in ("list", "steps", "cards", "kpi") and isinstance(p.get("items"), list):
                p["items"] = [x for j, x in enumerate(p["items"]) if (id(p), j) not in gone]
        b["parts"] = [p for p in b.get("parts") or [] if not (isinstance(p.get("items"), list) and not p["items"]
                                                              and p.get("t") in ("list", "steps", "cards", "kpi"))]
    return len(drop)


def has_visual(block: dict) -> bool:
    return any(p.get("t") in ("image", "chart", "kpi", "table", "timeline", "steps", "compare", "cards", "quote")
               for p in block.get("parts") or [])  # fmt: skip


# ------------------------------------------------------------------ the pipeline


@dataclass
class Env:
    """What the pipeline needs from the turn (injected: tests and the demo give their own)."""

    llm: object
    tok: object
    lang: str
    words: str
    kind: str
    aid: str
    emit: object  # emit(event dict)
    finder: object  # find(query, exclude, mid) -> Media | None
    tool: object | None = None  # tool(name, args) -> (step, result_text, ctx) ; None: no web, no statistics
    system: str = ""
    cache_salt: str | None = None
    deadline: float = 0.0
    level: str = "hirondelle"
    structured: str | None = None  # the endpoint's structured-output form (None: detect)
    pause: float = 0.0  # demo: a pause between two snapshots
    # research before writing (birds.harness.grounding): the subject the router chose (or the words' hint when it
    # is off), entity | topic | none, and why nothing may be looked up (secure mode, no egress: '' when it may)
    subject: str = ""
    research: str = "none"
    research_source: str = ""
    hint_only: bool = False
    own: str = ""  # Bird itself (about_intents.research_subject): Bird's official card, Bird's own visuals
    query: str = ""  # the router's standalone search query (office.query), searched in place of the subject
    avoid: tuple = ()  # the sources of a version the user rejected (a redo): never researched again
    unavailable: str = ""
    said: str = ""  # the user's earlier messages: their dates and figures are evidence, never removed by the audit
    free: bool = False  # the model writes freely (birds/canvas/free.py): longer plans, composed slides, notes
    stream_plan: bool = False  # send the plan sentence as the first words of the answer (the web app)
    redo: bool = False  # preserve an existing deck's direction on a requested rebuild


@dataclass
class Result:
    doc: dict | None
    outline: Outline | None = None
    raw_plan: str = ""
    usage: list[dict] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    lines: list[dict] = field(default_factory=list)
    plan: list[dict] = field(default_factory=list)  # the checklist (research, plan, write, check) as last sent
    lead: str = ""  # « 5 diapositives : Pourquoi composter, … »: the plan in one sentence, streamed first


class Progress:
    """The calm lines of the turn (« Plan : 8 diapositives »), sent whole on every change."""

    def __init__(self, env: Env):
        self.env, self.lines, self.lock = env, [], threading.Lock()

    def set(self, key: str, text: str, state: str = "done") -> None:
        with self.lock:
            for ln in self.lines:
                if ln["k"] == key:
                    if ln["text"] == text and ln["state"] == state:
                        return
                    ln.update(text=text, state=state)
                    break
            else:
                self.lines.append({"k": key, "text": text, "state": state})
            lines = [dict(x) for x in self.lines]
        self.env.emit({"type": "canvas_progress", "aid": self.env.aid, "lines": lines})


def _pl(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _domain(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


class Pipeline:
    def __init__(self, env: Env):
        self.env = env
        self.fr = env.lang != "en"
        self.res = Result(None)
        self.progress = Progress(env)
        self.lock = threading.Lock()
        self.sources: list[dict] = []  # {"n", "url", "title", "domain"}
        self.reads = 0
        self.fetched: list[str] = []  # texts read (the figure check's allowed set)
        self.used_pictures: set[str] = set()  # the sources of the pictures placed (never the same one twice)
        self.sheet = None  # grounding.Sheet: the subject's checked facts (research before writing)
        self.sheet_n: dict[int, int] = {}  # the sheet's source index -> this deck's source number
        self.steps: dict[str, dict] = {}  # the checklist shown in the chat (plan event): research, plan, write, check
        self.assigned: list[list[tuple[int, str]]] | None = None  # the sheet's lines, each given to one slide
        self.depth = depth_profile(env.kind, env.level)  # how far this document is taken (by level)

    # ---- generations
    def generate(self, message: str, max_tokens: int, schema_: dict | None = None, temperature: float = 0.4,
                 info: dict | None = None, think: int = 0) -> str:  # fmt: skip
        """One generation. ``info`` (optional) receives its ``finish_reason``: a write cut by the length limit is
        written again with more room (``write``), never kept half a sentence long."""
        from birds.harness import router
        from birds.harness.llm import STOP
        from birds.render import prompt as render_prompt

        msgs = ([{"role": "system", "content": self.env.system}] if self.env.system else []) + [
            {"role": "user", "content": message}]  # fmt: skip
        # ``think``: tokens of reasoning allowed before the text (never with a structured output, which is JSON from
        # its first token). The reasoning is the model's own and stays out of the document.
        think = think if schema_ is None else 0
        p = render_prompt(self.env.tok, msgs, [], bool(think))
        max_tokens += think
        extra: dict = {"temperature": temperature}
        if schema_ is not None:
            kind = self.env.structured
            if kind is None:
                kind = router.structured_kind(self.env.llm, deadline=time.monotonic() + 6) if router.probeable(
                    self.env.llm) else ""  # fmt: skip
                self.env.structured = kind
            extra.update(router.structured_extra(kind, schema_))
        if self.env.cache_salt:
            extra["cache_salt"] = self.env.cache_salt
        left = self.env.deadline - time.monotonic() if self.env.deadline else 120
        out = self.env.llm.generate(p, max_tokens, STOP, deadline=time.monotonic() + max(5.0, min(left, 90.0)),
                                    extra=extra)  # fmt: skip
        with self.lock:
            self.res.usage.append({k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "seconds",
                                                            "busy_seconds", "cached_tokens", "finish_reason")
                                   if k in out})  # fmt: skip
        if info is not None:
            info["finish_reason"] = out.get("finish_reason")
        text = str(out.get("text") or "")
        if think:
            if "</think>" in text:
                text = text.rpartition("</think>")[2].lstrip()
            elif out.get("finish_reason") == "length" or text.lstrip().startswith("<think>"):
                text = ""  # the reasoning took all the room: nothing was written (the caller writes again, plainly)
            with self.lock:
                self.res.counts["thought"] = self.res.counts.get("thought", 0) + 1
        return text

    # ---- 0 bis. framing: the model thinks about the reader and the questions before it plans
    def brief(self) -> str:
        """Working notes written by the model before the plan (deep documents): who reads, what they must be able
        to decide, the questions the document has to answer, the facts worth looking for. The plan call is a
        structured output (JSON from its first token): it cannot reason in the open, so the reasoning happens here,
        one short call earlier. Fails open: no notes, the plan is written as before."""
        e = self.env
        if not self.depth.brief:
            return ""
        left = e.deadline - time.monotonic() if e.deadline else 120
        if left < 60:
            return ""
        fr = self.fr
        try:
            raw = self.generate(e.words.strip()[:1500] + "\n\n" + BRIEF["fr" if fr else "en"], BRIEF_TOKENS, None, 0.3)
        except Exception as ex:  # noqa: BLE001 - framing never costs the document
            self.res.repairs.append(f"brief skipped ({type(ex).__name__})")
            return ""
        notes = _brief_clean(raw)
        if not notes:
            return ""
        self.res.counts["brief"] = 1
        return ("Cadrage (tes notes de travail, à suivre pour le plan) :\n" if fr else
                "Framing (your working notes, to follow for the plan):\n") + notes  # fmt: skip

    # ---- 1. plan
    def plan(self) -> Outline | None:
        e = self.env
        depth = depth_of(e.level)
        self.progress.set("plan", "Plan en cours…" if self.fr else "Planning…", "running")
        sh = self.sheet
        cap = evidence_cap(e.kind, e.words, len(sh.lines)) if sh is not None and sh.found and not sh.own and \
            sh.widget is not None else None  # fmt: skip
        if cap and self.depth.deep and e.tool is not None:
            cap = None  # every section of a deep document searches facts of its own: the sheet no longer bounds it
        if cap:
            self.res.counts["evidence_cap"] = cap
        note = self._sheet_note()
        framing = self.brief()
        if framing:
            note = (note + "\n" if note else "") + framing
        prompt = plan_message(e.words, e.kind, e.lang, depth, note, cap, free=e.free)
        if e.kind == "deck" and not e.redo:
            from . import deck_directions

            prompt += deck_directions.suggest(e.words, e.lang)
        raw = self.generate(prompt,
                            PLAN_TOKENS * (2 if e.free else 1), schema(e.kind, e.words, e.free), 0.3)  # fmt: skip
        self.res.raw_plan = raw
        o = parse_outline(raw, e.kind, e.words, e.lang, self.res.repairs, cap, free=e.free)
        if o is None:
            return None
        if not o.title:
            from . import convert

            o.title = convert.subject(e.words) or ("Présentation" if self.fr else "Presentation")
        n = len(o.items)
        unit = (_pl(n, "diapositive", "diapositives") if e.kind == "deck" else _pl(n, "section", "sections")) if \
            self.fr else (_pl(n, "slide", "slides") if e.kind == "deck" else _pl(n, "section", "sections"))  # fmt: skip
        self.progress.set("plan", (f"Plan : {unit}" if self.fr else f"Plan: {unit}"))
        # the first words of the answer, as soon as the plan is read (before: nothing streamed for 23-48 s)
        self.res.lead = plan_sentence(o, e.kind, e.lang)
        if e.stream_plan and self.res.lead:
            e.emit({"type": "delta", "content": self.res.lead + "\n\n"})
        if self.sheet is not None:  # a researched subject: the plan's memory is an intention, never a fact
            self.demote(o)
            if self.sheet.found and not self.sheet.own:
                from birds.harness import grounding

                self.assigned = grounding.assign_lines(self.sheet, [it.title for it in o.items])
        return o

    def facts_fallback(self, o: Outline) -> None:
        """Safety net (the model plans, this only fills a gap): a plan that asks no fact at all (seen live on « une
        note de synthèse sur le vélo en ville »: seven sections of generalities) gets web facts for its first
        sections that carry content, each searched on its own title and the subject."""
        from . import convert

        deep = self.depth.deep
        if not deep and sum(1 for it in o.items if it.data in ("web", "statistics")) >= 2:
            return
        subject = convert.subject(self.env.words) or o.title
        if self.sheet is not None and self.sheet.subject:  # « {title} {subject} »: each section on the real subject
            subject = self.sheet.subject
        n = 0
        for it in o.items:
            if n >= (self.depth.reads if deep else MAX_READS - 2):
                break  # a deep document: every section that carries content looks for facts of its own
            if it.data == "none" and it.visual not in ("quote",):
                it.data, it.search = "web", f"{it.title} {subject}"[:120]
                n += 1
        if n:
            self.res.repairs.append(f"no fact planned: web facts for {n} item(s)")

    # ---- 0. research before writing (birds.harness.grounding)
    def research(self) -> None:
        from birds.harness import grounding

        e = self.env
        if not e.subject or e.research == "none":
            return
        self.step("research", "running", ("Recherche sur « " if self.fr else "Research on \"") + e.subject[:30] +
                  (" »" if self.fr else "\""))  # fmt: skip
        choice = grounding.Choice(e.subject, e.research, e.research_source or "model", e.hint_only, own=e.own,
                                  query=e.query, avoid=tuple(e.avoid or ()))
        full = depth_of(e.level) == "full"
        left = (e.deadline - time.monotonic() - 30.0) if e.deadline else 99.0
        budget = max(0.0, min(self.depth.sheet_s or (grounding.BUDGET_FULL_S if full else grounding.BUDGET_FAST_S),
                              left))  # fmt: skip
        try:
            sh = grounding.build(e.tool if budget > 0 else None, choice, e.lang, full=full, budget_s=budget,
                                 unavailable=e.unavailable, words=e.words)  # fmt: skip
        except Exception:  # noqa: BLE001 - research that fails is said in the file, never a broken turn
            sh = grounding.Sheet(subject=e.subject, status="none", research=e.research)
        if e.hint_only and not sh.found:  # router off: a guessed subject with no real card is not a subject at all
            self.res.counts["research"] = sh.as_dict()
            self.step("research", "unavailable", "")
            self.steps.pop("research", None)
            self.sheet = None
            return
        self.sheet = sh
        for i, src in enumerate(sh.sources, 1):
            n = self.sheet_n[i] = self.source(src["url"], src["title"])
            with self.lock:
                for x in self.sources:
                    if x["n"] == n and src.get("licence"):
                        x["licence"] = src["licence"]
        if sh.corpus:
            with self.lock:
                self.fetched.append(grounding.corpus_of(sh))
        self.res.counts["research"] = sh.as_dict()
        if sh.widget:
            self.env.emit({"type": "canvas_research", "aid": e.aid, "widget": sh.widget, "sources": len(sh.sources)})
        if sh.found:
            names = " · ".join(dict.fromkeys("Wikipédia" if "wikipedia.org" in s["url"] else "Wikidata" if
                                             "wikidata.org" in s["url"] else _domain(s["url"]) for s in sh.sources))
            note = f"{names} — " + (_pl(len(sh.sources), "source", "sources"))  # fmt: skip
            self.step("research", "done", note)
        elif sh.status == "unavailable":
            self.step("research", "unavailable", "hors ligne" if self.fr else "offline")
        else:
            self.step("research", "failed", "aucune source trouvée" if self.fr else "no source found")

    def _sheet_note(self, title: str | None = None, index: int | None = None) -> str:
        """The sheet for the plan (all of it), or for one slide: its own lines only (each line of the sheet is
        given to one slide, ``grounding.assign_lines``), so that two slides never get the same facts to write."""
        from birds.harness import grounding

        sh = self.sheet
        if sh is None:
            return ""
        if index is not None and self.assigned is not None and index < len(self.assigned):
            lines = self.assigned[index]
        else:
            lines = grounding.lines_for(sh, title, 3) if title is not None and sh.found else None
        return grounding.note(sh, self.env.lang, self.sheet_n, lines)

    def demote(self, o: Outline) -> None:
        """The plan's own facts are the model's memory: one no source carries (the request, the sheet) becomes an
        intention for its slide, never a « fact to use » (seen live: names and dates written from memory, then kept
        by the figure check because the plan had said them)."""
        from birds.harness import crew_checks as cc

        pool = set(re.findall(r"[a-z0-9]{3,}", cc.fold(self.env.words + "\n" + "\n".join(self.fetched))))
        moved = 0
        for it in o.items:
            keep = []
            for f in it.facts:
                words = re.findall(r"[a-z0-9]{3,}", cc.fold(f))
                if words and sum(w in pool for w in words) >= 0.7 * len(words):
                    keep.append(f)
                else:
                    it.ideas.append(f)
                    moved += 1
            it.facts = keep
        if moved:
            self.res.counts["planned_facts_demoted"] = moved

    def step(self, key: str, status: str, note: str = "") -> None:
        """The chat's checklist (the ``plan`` event plan.js renders): research, plan, writing, check."""
        labels = {"research": ("Recherche sur le sujet", "Research on the subject"), "plan": ("Plan", "Outline"),
                  "write": ("Rédaction", "Writing"), "check": ("Vérification des faits", "Fact check")}  # fmt: skip
        if status == "unavailable" and not note:
            return
        self.steps[key] = {"kind": key, "label": labels[key][0 if self.fr else 1], "status": status,
                           **({"note": note[:60]} if note else {})}  # fmt: skip
        if "research" not in self.steps:  # no research this turn: the canvas progress lines suffice
            return
        order = [self.steps.get(k) or {"kind": k, "label": labels[k][0 if self.fr else 1], "status": "todo"}
                 for k in ("research", "plan", "write", "check")]  # fmt: skip
        self.res.plan = [dict(x) for x in order]
        try:
            self.env.emit({"type": "plan", "items": order, "final": all(x["status"] != "todo" and x["status"] !=
                                                                         "running" for x in order)})  # fmt: skip
        except Exception:  # noqa: BLE001 - the checklist is a view, never a failure
            pass

    # ---- the document as it stands
    def skeleton(self, o: Outline) -> dict:
        doc = dsl.empty(o.kind, self.env.lang)
        doc["title"], doc["subtitle"] = o.title, o.subtitle
        if o.kind == "deck" and o.cover:
            doc["cover"] = {"query": o.cover}
        if o.style:
            doc["_style"] = dict(o.style)  # the free canvas: read by free.settle (turn.finish_doc)
        if o.pages:
            doc["_pages"] = {("title_page" if k == "cover" else k): v for k, v in o.pages.items()}
        doc["blocks"] = [{"id": f"b{i + 1}", "title": it.title, "parts": [], "notes": "", "pending": True,
                          **({"layout": it.layout} if it.layout else {})} for i, it in enumerate(o.items)]  # fmt: skip
        doc["media"] = {}
        return doc

    def snapshot(self, doc: dict) -> None:
        import copy

        from birds.web.canvas_web import public

        from . import placeholders

        shown = copy.deepcopy(doc)
        placeholders.clean(shown, calls=False)  # while it is written too: never « <option A> », a slot card, a dead « [n] »
        self.env.emit({"type": "canvas", "phase": "stream", "aid": self.env.aid, "base": None,
                       "kind": self.env.kind, "label": "", "open": True, "doc": public(shown)})  # fmt: skip
        if self.env.pause:
            time.sleep(self.env.pause)

    def media(self, doc: dict, entry: dict) -> None:
        doc.setdefault("media", {})[entry["id"]] = {k: entry[k] for k in ("kind", "alt", "credit", "licence", "source",
                                                                           "w", "h", "query", "title")}  # fmt: skip
        self.env.emit({"type": "canvas_media", "aid": self.env.aid, "media": [entry]})

    # ---- 2. gather
    def source(self, url: str, title: str) -> int:
        with self.lock:
            for s in self.sources:
                if s["url"] == url:
                    return s["n"]
            n = len(self.sources) + 1
            self.sources.append({"n": n, "url": url, "title": _s(title, 120) or _domain(url), "domain": _domain(url)})
            return n

    def find_image(self, query: str, mid: str, retry: bool = False) -> dict | None:
        """A free-licence picture for ``query``, never one already placed in this deck (the same file twice was
        seen live: three slides of « uniquement » got one studio photo). What each source answered is sent as a
        ``canvas_image_trace`` event (statuses only: the diagnosis of a missing picture, scripts/image_eval.py)."""
        if not query:
            return None
        with images.tracing() as log:
            got = self._find_image(query, mid, retry)
        try:
            self.env.emit({"type": "canvas_image_trace", "aid": self.env.aid, "q": query[:80], "found": bool(got),
                           "trace": images.public_trace(log)})  # fmt: skip
        except Exception:  # noqa: BLE001 - the trace is a diagnosis, never a failure
            pass
        return got

    def own(self) -> bool:
        """The deck is about Bird itself and its research is Bird's official card (tool data, never the words)."""
        return self.sheet is not None and bool(self.sheet.own)

    def _find_image(self, query: str, mid: str, retry: bool = False) -> dict | None:
        from . import brand

        own = self.own()
        if own and (mid == "w0" or brand.about_bird(query)):  # Bird itself: Bird's own visuals, never stock
            with self.lock:  # chosen and reserved at once: the searches run in parallel
                m = brand.pick(sorted(self.used_pictures), mid, self.env.lang, cover=mid == "w0")
                if m is None:
                    return None
                self.used_pictures.add(m.source)
            return images.to_entry(m, query)
        try:
            terms = self._terms()
            # the cover, or a picture of the subject itself: a picture of THIS subject, never a namesake's
            # (« Boulogne » found a painting of Boulogne-sur-Mer, the cover an « eutrophication&hypoxia » photo)
            anchored = terms is not None and (mid == "w0" or images.names_subject(query, terms))
            refused: list[str] = []
            for _ in range(3 if anchored else 2):
                with self.lock:
                    used = sorted(self.used_pictures) + refused
                m = self.env.finder(query, used, mid)
                if m is None and retry:
                    short = images.short_query(query)
                    if short and short != query and not (anchored and not images.names_subject(short, terms)):
                        m = self.env.finder(short, used, mid)
                if own and brand.a_bird(m):  # a stock bird never stands for Bird: a placeholder rather
                    return None
                if m is None:
                    return None
                if anchored and not images.on_subject(m.title, terms):
                    refused.append(m.source or m.title or m.id)
                    with self.lock:
                        self.res.counts["pictures_off_subject"] = self.res.counts.get("pictures_off_subject", 0) + 1
                    continue
                key = m.source or m.title or m.id
                with self.lock:
                    if key not in self.used_pictures:
                        self.used_pictures.add(key)
                        return images.to_entry(m, query)
            return None
        except Exception:  # noqa: BLE001 - a picture search that fails is a placeholder, never a broken turn
            return None

    def _terms(self) -> dict | None:
        """What tells the researched subject apart from its namesakes (images.subject_terms), from its card."""
        sh = self.sheet
        if sh is None or not sh.found or sh.own or not sh.widget:
            return None
        return images.subject_terms(sh.widget, sh.subject, [t for _, t in sh.lines])

    def statistics(self, it: Item) -> tuple[dict | None, list[Fact]]:
        step, text, ctx = self.env.tool("get_statistics", {"indicator": it.indicator, "places": it.places or "",
                                                            "since": it.since or ""})  # fmt: skip
        if step.error or not getattr(ctx, "charts", None):
            return None, []
        spec = ctx.charts[-1]
        src = spec.get("data_source") or {}
        url = str(src.get("url") or "")
        n = (
            self.source(url, f"{src.get('label', '')} {src.get('dataset', '')}".strip())
            if url.startswith("https://")
            else 0
        )
        from birds.harness import chartsense

        structured = chartsense.src_of(spec)
        line = chartsense.source_line(structured, self.env.lang).split(":", 1)[-1].strip()  # « Eurostat (…) · CC BY »
        kind = it.chart_type if it.chart_type in dsl.CHART_TYPES else spec.get("type")  # the planner's choice first
        part = {"t": "chart", "type": kind if kind in dsl.CHART_TYPES else "line",
                "unit": str(spec.get("unit") or "")[:8], "title": str(spec.get("title") or "")[:120],
                "columns": [str(c)[:80] for c in spec.get("columns") or []][:7],
                "rows": [[str(r[0])[:80]] + list(r[1:7]) for r in spec.get("rows") or []][: dsl.MAX_ROWS],
                "source": (line + (f" [{n}]" if n else ""))[:200], "origin": "statistics",
                "src": structured}  # fmt: skip
        try:
            shaped, _ = chartsense.finish(part, self.env.lang)  # the guard: a type that fits, a takeaway, alt text
            part = dsl._part_ok(shaped or part)
        except Exception:  # noqa: BLE001 - a series that does not fit the chart shape is not drawn
            return None, []
        facts_txt = re.search(r"données réelles[^.]*\.\s*(.+?)\. Ne redessine|real data[^.]*\.\s*(.+?)\. Do not", text)
        facts = []
        if facts_txt:
            for f in re.split(r"\s;\s|;\s", (facts_txt.group(1) or facts_txt.group(2) or "")):
                if f.strip():
                    facts.append(Fact(_s(f, FACT_CHARS), n))
        with self.lock:
            self.fetched.append(text)
        return part, facts

    def web(self, it: Item) -> list[Fact]:
        from birds.harness import crew_checks as cc

        query = it.search or f"{it.title} {self.env.words[:80]}"
        d = self.depth
        own = self.own()
        if own and _BIRD_WORD.search(query):  # Bird itself: its official card is the source, the web's « Bird » is not
            return []
        step, text, ctx = self.env.tool("web_search", {"query": query[:200], "max_results": 4})
        if step.error:
            return []
        if own:  # another Bird (a scooter company, the animal, a film) never speaks for Bird
            step.info = {**(step.info or {}), "results": [
                r for r in (step.info or {}).get("results") or [] if not _BIRD_WORD.search(
                    f"{r.get('title', '')} {r.get('snippet', '')} {r.get('url', '')}")]}  # fmt: skip
        head = [w for w in re.findall(r"[\wÀ-ÿ'-]{4,}", f"{it.title} {it.search}")][:8]
        # a result that shares no word with the slide is not its source (seen live: « Équipe de Jordanie de
        # football — Wikipédia » and the « L » article cited in a deck on night trains)
        want = {cc.fold(w)[:6] for w in head if cc.fold(w) not in _COMMON}
        results = [r for r in (step.info or {}).get("results") or []
                   if want & {cc.fold(w)[:6] for w in re.findall(r"[\wÀ-ÿ'-]{4,}",
                                                                 f"{r.get('title', '')} {r.get('snippet', '')}")}]  # fmt: skip
        facts: list[Fact] = []
        from birds.harness.tools.web import page_blocked  # a site that refused read_page lately: never asked again

        pages = 0
        for r in [r for r in results if not page_blocked(str(r.get("url") or ""))][: 2 + d.pages]:
            url = str(r.get("url") or "")
            if not url.startswith("https://"):
                continue
            with self.lock:  # the document's budget of pages, counted page by page
                go = self.reads < d.reads and time.monotonic() < self.gather_until
                if go:
                    self.reads += 1
            if not go:
                break
            step2, page, _ = self.env.tool("read_page", {"url": url}, ctx=ctx)
            if step2.error or step2.flags:
                with self.lock:
                    self.reads -= 1  # a page that gave nothing does not count against the budget
                continue  # a page that talks to the assistant is never given to a model
            body = page.split("\n\n", 1)[-1]
            ext = cc.evidence(body, head, None, d.extract, need_figure=False)
            sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", ext) if 40 <= len(s) <= 400]
            title = (re.search(r"^Title: ([^\n]+)", page, re.M) or [None, r.get("title") or ""])[1]
            if sents:
                n = self.source(url, title)
                room = d.facts if d.pages == 1 else max(2, (d.facts + 1) // 2 + (1 if not pages else 0))
                facts += [Fact(_s(s, d.fact_chars), n) for s in sents[:room]]
                with self.lock:
                    self.fetched.append(body[:20000])
                pages += 1
                if pages >= d.pages or time.monotonic() > self.gather_until:
                    break  # a deep document crosses two or three sites for one section, never one page alone
        if not facts:  # no page kept: the search snippets, each with its own source
            for r in results[:3]:
                url, snip = str(r.get("url") or ""), _s(r.get("snippet"), d.fact_chars)
                if url.startswith("https://") and len(snip) >= 40:
                    facts.append(Fact(snip, self.source(url, str(r.get("title") or ""))))
                    with self.lock:
                        self.fetched.append(snip)
        return facts[: d.facts]

    def gather(self, o: Outline, i: int, full: bool) -> Gathered:
        it = o.items[i]
        got = Gathered()
        if not full or self.env.tool is None or time.monotonic() > self.gather_until:
            return got
        try:
            if it.data == "statistics" and it.indicator:
                got.chart, got.facts = self.statistics(it)
                if got.chart:
                    with self.lock:
                        self.res.counts["charts_data"] = self.res.counts.get("charts_data", 0) + 1
                        self.res.counts.setdefault("chart_from", []).append(got.chart["source"].split(" [")[0])
            if it.data == "web" or (it.data == "statistics" and not got.chart):
                got.facts += self.web(it)
        except Exception as e:  # noqa: BLE001 - a tool that fails leaves the slide to its plan, never the turn
            got.error = type(e).__name__
        return got

    def write(self, o: Outline, i: int, got: Gathered, redo: str = "") -> dict:
        """``redo``: what the review found wrong with the first version of this slide or section (``review``)."""
        repairs: list[str] = []
        info: dict = {}
        try:
            d = self.depth
            room = d.write_tokens or WRITE_TOKENS[o.kind]
            if self.env.free:  # the free canvas: room for a composed slide with its notes, a long section
                from . import free as fr

                room = max(room, fr.FREE_WRITE_TOKENS[o.kind])
            message = write_message(o, i, self.env.words, self.env.lang, got, self._sheet_note(o.items[i].title, i),
                                    deep=d.deep, max_facts=d.facts + 2, free=self.env.free)  # fmt: skip
            if redo:
                message += REDO_NOTE["fr" if self.fr else "en"].format(problem=redo)
            text = self.generate(message, room, info=info, think=d.think_tokens if d.think else 0)
            cut = info.get("finish_reason") == "length"
            left = self.env.deadline - time.monotonic() if self.env.deadline else 120
            if (cut or not text.strip()) and left > REWRITE_MIN_S:
                # cut by the length limit (the last sentence or point stops mid-way), or nothing came back: written
                # once more, with more room. Before, a cut slide was kept as it was and an empty one filled by rote
                first = dict(info)
                try:
                    again = self.generate(message, int(room * REWRITE_ROOM), info=info)
                except Exception as e:  # noqa: BLE001 - the longer try failed: the first text, cut, is still a slide
                    again = ""
                    info.update(first)
                    repairs.append(f"slide {i + 1} second write failed ({type(e).__name__}): first version kept")
                if again.strip() and (info.get("finish_reason") != "length" or len(again) > len(text)):
                    text = again
                repairs.append(f"slide {i + 1} {'cut by the length limit' if cut else 'came back empty'}: written again"
                               + ("" if info.get("finish_reason") != "length" else ", still cut"))  # fmt: skip
                with self.lock:
                    self.res.counts["rewritten"] = self.res.counts.get("rewritten", 0) + 1
        except Exception as e:  # noqa: BLE001 - a slide the endpoint failed to write is filled by the check
            repairs.append(f"slide {i + 1} not written ({type(e).__name__})")
            text = ""
        block = read_block(text, o, i, self.env.lang, repairs, free=self.env.free)
        with self.lock:
            self.res.repairs += repairs
        return block

    # ---- the whole turn
    def run(self) -> Result:
        e = self.env
        t0 = time.monotonic()
        self.research()
        self.step("plan", "running")
        o = self.plan()
        self.res.outline = o
        self.step("plan", "done" if o is not None else "failed")
        if o is None:
            self.progress.set("plan", "Plan illisible : rédaction directe" if self.fr else "Plan unreadable: writing "
                              "directly", "done")  # fmt: skip
            return self.res
        full = depth_of(e.level) == "full" and e.tool is not None
        if full:
            self.facts_fallback(o)
        self.step("write", "running")
        doc = self.skeleton(o)
        self.snapshot(doc)
        self.gather_until = time.monotonic() + self.depth.gather_s
        n = len(o.items)
        wants_image = [i for i, it in enumerate(o.items) if it.query and (it.visual == "image"
                                                                           or it.layout.startswith("image"))]
        for i in wants_image:
            if not o.items[i].query:
                o.items[i].query = o.items[i].title
        if full:
            self.progress.set("gather", "Recherche des faits et des données…" if self.fr else "Gathering facts and "
                              "data…", "running")  # fmt: skip
        if wants_image or doc.get("cover"):
            self.progress.set("images", "Recherche d'images libres…" if self.fr else "Searching free pictures…",
                              "running")  # fmt: skip
        self.progress.set("write", (f"Rédaction : 0/{n}" if self.fr else f"Writing: 0/{n}"), "running")
        written: dict[int, dict] = {}
        gathered: dict[int, Gathered] = {}
        found: dict[int, dict | None] = {}
        pool = ThreadPoolExecutor(max_workers=WORKERS)
        try:
            jobs = {}
            cover_q = (doc.get("cover") or {}).get("query")
            if cover_q:
                jobs[pool.submit(self.find_image, cover_q, "w0", full)] = ("cover", -1)
            for i in wants_image:
                jobs[pool.submit(self.find_image, o.items[i].query, f"w{i + 1}", full)] = ("image", i)

            def chain(i: int):
                got = self.gather(o, i, full)
                gathered[i] = got
                return got

            for i in range(n):
                jobs[pool.submit(chain, i)] = ("gather", i)
            waiting_write: dict[int, Gathered] = {}
            while jobs:
                left = (e.deadline - time.monotonic()) if e.deadline else 60
                done, _ = wait(list(jobs), timeout=max(0.2, min(1.0, left)), return_when=FIRST_COMPLETED)
                if not done and e.deadline and time.monotonic() > e.deadline - 8:
                    self.res.repairs.append(f"budget reached: {len(jobs)} job(s) left")
                    break
                changed = False
                for f in done:
                    what, i = jobs.pop(f)
                    try:
                        value = f.result()
                    except Exception as ex:  # noqa: BLE001
                        self.res.repairs.append(f"{what} {i} failed ({type(ex).__name__})")
                        value = None
                    if what == "cover":
                        if value:
                            self.media(doc, value)
                            doc["cover"]["media"] = value["id"]
                            changed = True
                    elif what == "image":
                        found[i] = value
                        if value:
                            self.media(doc, value)
                        if i in written:
                            self._place_image(o, doc, i, written[i])
                            changed = True
                        elif i in waiting_write:  # its picture was awaited to write the slide
                            g = waiting_write.pop(i)
                            g.media = value
                            jobs[pool.submit(self.write, o, i, g)] = ("write", i)
                    elif what == "gather":
                        g = value or Gathered()
                        if g.chart:
                            self.progress.set("charts", self._charts_line())
                        if i in wants_image and i not in found:
                            waiting_write[i] = g  # the slide is written knowing whether a photo sits beside it
                        else:
                            g.media = found.get(i)
                            jobs[pool.submit(self.write, o, i, g)] = ("write", i)
                    elif what == "write":
                        block = value or {"id": f"b{i + 1}", "title": o.items[i].title, "parts": [], "notes": ""}
                        g = gathered.get(i) or Gathered()
                        if g.chart:
                            block["parts"] = [p for p in block["parts"] if p.get("t") != "chart"] + [g.chart]
                        written[i] = block
                        self._place_image(o, doc, i, block)
                        doc["blocks"][i] = block
                        changed = True
                        self.progress.set("write", (f"Rédaction : {len(written)}/{n}" if self.fr else
                                                    f"Writing: {len(written)}/{n}"),
                                          "done" if len(written) == n else "running")  # fmt: skip
                if changed:
                    self.snapshot(doc)
                if full and not any(w == "gather" for w, _ in jobs.values()):
                    self.progress.set("gather", self._gather_line(), "done")
                if not any(w in ("image", "cover") for w, _ in jobs.values()) and (wants_image or cover_q):
                    self.progress.set("images", self._images_line(found, cover_q, doc), "done")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        for i in range(n):  # a slide never written (budget): its planned facts, else its intent
            if i not in written:
                doc["blocks"][i] = {"id": f"b{i + 1}", "title": o.items[i].title, "parts": [], "notes": ""}
        self.step("write", "done")
        self.enrich(o, doc, gathered, written)
        for _ in range(max(1, self.depth.review_rounds)):  # a second look at Chouette and Albatros, if the first
            if not self.review(o, doc, gathered, written):  # found something to write again
                break
        self.check(o, doc, gathered, full)
        self.res.doc = doc
        self.res.counts["seconds"] = round(time.monotonic() - t0, 1)
        self.res.lines = self.progress.lines
        return self.res

    def review(self, o: Outline, doc: dict, gathered: dict, written: dict) -> bool:
        """Bird re-reads the whole deck or document against the request before it is checked and shown: ONE short
        structured call names up to ``REVIEW_MAX`` slides or sections that do not do their job (empty, cut, beside
        the request, repeating another one, too thin for what was asked), and each is written again once, told why.
        A rewrite that comes back thinner than the first version is not kept. Fails open: an unreadable verdict,
        an endpoint error or too little time leave the document as written. Before 06/12/2026 nothing re-read a
        document: every check was code that removed content, none improved it."""
        e, n = self.env, len(o.items)
        left = e.deadline - time.monotonic() if e.deadline else 120
        if left < REVIEW_MIN_S or n < 2:
            return False
        try:
            raw = self.generate(review_message(o, doc, e.words, e.lang, self.depth.review_chars), REVIEW_TOKENS,
                                review_schema(n), 0.0)  # fmt: skip
        except Exception as ex:  # noqa: BLE001 - the review never costs the document
            self.res.repairs.append(f"review skipped ({type(ex).__name__})")
            return False
        flagged = review_parse(_json(raw), n)
        self.res.counts["reviewed"] = self.res.counts.get("reviewed", 0) + 1
        if not flagged:
            return False
        self.progress.set("check", "Relecture : passages à reprendre…" if self.fr else "Review: rewriting passages…",
                          "running")  # fmt: skip
        pool = ThreadPoolExecutor(max_workers=min(WORKERS, len(flagged)))
        try:
            jobs = {pool.submit(self.write, o, i, gathered.get(i) or Gathered(), why): (i, why) for i, why in flagged}
            for fut, (i, why) in jobs.items():
                wait_s = max(1.0, (e.deadline - time.monotonic() - 10) if e.deadline else 90.0)
                try:
                    block = fut.result(timeout=wait_s)
                except Exception:  # noqa: BLE001 - a rewrite that failed or ran late: the first version stays
                    self.res.repairs.append(f"review: slide {i + 1} not rewritten in time")
                    continue
                old = doc["blocks"][i]
                if _weight(block) < REVIEW_KEEP * _weight(old) or not block.get("parts"):
                    self.res.repairs.append(f"review: slide {i + 1} rewrite thinner than the first version, not kept")
                    continue
                g = gathered.get(i)
                if g is not None and g.chart:  # the official series stays the slide's chart, as after the first write
                    block["parts"] = [p for p in block["parts"] if p.get("t") != "chart"] + [g.chart]
                elif any(p.get("t") == "chart" for p in old.get("parts") or []) and not any(
                        p.get("t") == "chart" for p in block["parts"]):  # fmt: skip
                    block["parts"] = block["parts"] + [p for p in old["parts"] if p.get("t") == "chart"]
                kept = [p for p in old.get("parts") or [] if p.get("t") == "image"]  # the picture found stays
                if kept and not any(p.get("t") == "image" for p in block["parts"]):
                    block["parts"] = block["parts"] + kept
                doc["blocks"][i] = block
                written[i] = block
                self.res.counts["review_rewritten"] = self.res.counts.get("review_rewritten", 0) + 1
                self.res.repairs.append(f"review: slide {i + 1} rewritten ({why[:80]})")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self.snapshot(doc)
        return True

    # ---- 3 ter. richness (deep documents): a section with sources that stays thin is developed once
    def enrich(self, o: Outline, doc: dict, gathered: dict, written: dict) -> None:
        """Code only counts, the model writes: a section that had facts to use and came back under the level's
        floor of words is written again once, told to develop it with those facts. A rewrite that is not heavier
        is not kept. Before 09/12/2026 every check removed content and none asked for more."""
        e, d = self.env, self.depth
        if not d.min_words:
            return
        left = e.deadline - time.monotonic() if e.deadline else 120
        if left < REVIEW_MIN_S:
            return
        fr = self.fr
        thin = []
        for i, b in enumerate(doc.get("blocks") or []):
            g = gathered.get(i)
            words_n = len(re.findall(r"[\wÀ-ÿ'-]+", dsl.block_dsl({**b, "title": ""}, ids=False)))
            has_table = any(p.get("t") in ("table", "chart", "timeline") for p in b.get("parts") or [])
            if i in written and g is not None and g.facts and words_n < d.min_words and not has_table:
                thin.append((i, words_n))
        if not thin:
            return
        self.progress.set("check", "Sections à développer…" if fr else "Developing thin sections…", "running")
        pool = ThreadPoolExecutor(max_workers=min(WORKERS, len(thin)))
        try:
            why = ("la section est trop courte ({n} mots) alors que des faits sourcés sont fournis : développe-la "
                   "avec ces faits, un exemple concret et ce que cela change pour le lecteur" if fr else
                   "the section is too short ({n} words) although sourced facts are provided: develop it with those "
                   "facts, a concrete example and what it changes for the reader")  # fmt: skip
            jobs = {pool.submit(self.write, o, i, gathered[i], why.format(n=k)): i for i, k in thin[:4]}
            for fut, i in jobs.items():
                wait_s = max(1.0, (e.deadline - time.monotonic() - 10) if e.deadline else 90.0)
                try:
                    block = fut.result(timeout=wait_s)
                except Exception:  # noqa: BLE001 - the first version stays
                    continue
                old = doc["blocks"][i]
                if _weight(block) <= _weight(old) or not block.get("parts"):
                    continue
                for t in ("chart", "image"):  # what the harness had placed stays
                    kept = [p for p in old.get("parts") or [] if p.get("t") == t]
                    if kept and not any(p.get("t") == t for p in block["parts"]):
                        block["parts"] = block["parts"] + kept
                doc["blocks"][i] = block
                written[i] = block
                self.res.counts["enriched"] = self.res.counts.get("enriched", 0) + 1
                self.res.repairs.append(f"richness: section {i + 1} developed")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self.snapshot(doc)

    def _place_image(self, o: Outline, doc: dict, i: int, block: dict) -> None:
        it = o.items[i]
        if not it.query or not (it.visual == "image" or it.layout.startswith("image")) or \
                i not in self._found_keys(doc, i):  # fmt: skip
            return
        entry = self._entry(doc, i)
        have = next((p for p in block["parts"] if p.get("t") == "image"), None)
        if have is not None:
            if entry and not have.get("media"):  # the picture arrived after the slide was written
                have["media"] = entry
                have.pop("missing", None)
            return
        q = images.clean_query(it.query)
        part = {"t": "image", "query": q, "alt": q, "caption": ""}
        if entry:
            part["media"] = entry
        else:
            part["missing"] = True
        block["parts"].append(part)

    def _found_keys(self, doc: dict, i: int) -> set[int]:
        return {i} if f"w{i + 1}" in (doc.get("media") or {}) or self._searched(i) else set()

    def _searched(self, i: int) -> bool:
        return True  # called once the search ended (found or not): see run()

    def _entry(self, doc: dict, i: int) -> str | None:
        mid = f"w{i + 1}"
        return mid if mid in (doc.get("media") or {}) else None

    def _charts_line(self) -> str:
        n = self.res.counts.get("charts_data", 0)
        frm = ", ".join(dict.fromkeys(self.res.counts.get("chart_from") or []))
        return (f"{_pl(n, 'graphique', 'graphiques')} à partir de {frm}" if self.fr
                else f"{_pl(n, 'chart', 'charts')} from {frm}")  # fmt: skip

    def _gather_line(self) -> str:
        n = len(self.sources)
        if not n:
            return "Aucune source web retenue" if self.fr else "No web source kept"
        return (f"Recherche : {_pl(n, 'source retenue', 'sources retenues')}" if self.fr
                else f"Research: {_pl(n, 'source kept', 'sources kept')}")  # fmt: skip

    def _images_line(self, found: dict, cover_q, doc: dict) -> str:
        got = sum(1 for v in found.values() if v) + (1 if (doc.get("cover") or {}).get("media") else 0)
        miss = sum(1 for v in found.values() if not v)
        line = _pl(got, "image trouvée", "images trouvées") if self.fr else _pl(got, "picture found", "pictures found")
        if miss:
            line += f", {_pl(miss, 'à ajouter', 'à ajouter')}" if self.fr else f", {miss} to add"
        return line

    # ---- 4. check
    def check(self, o: Outline, doc: dict, gathered: dict, full: bool) -> None:
        from birds.harness import crew_checks as cc

        if full:
            self.progress.set("check", "Vérification…" if self.fr else "Checking…", "running")
        from birds.harness import grounding

        # on a researched subject the plan's facts are not evidence: only what a tool returned, the request, and the
        # plan's facts that one of them carries (``demote``) may let a figure stay
        facts_all = [f.text for g in gathered.values() for f in g.facts] + (
            [] if self.sheet is not None else [f for it in o.items for f in it.facts])
        chart_vals = [str(v) for g in gathered.values() if g.chart for r in g.chart["rows"] for v in r[1:]]
        allowed = cc.allowed_figures(self.env.words, self.env.said, *facts_all, *self.fetched, " ".join(chart_vals))
        # a sum, an average or a growth computed from the request's own table is a figure of the request (seen: the
        # sales deck lost « 1 895 k€ », « +29 % », « 32,5 % » that the chart's takeaway itself printed)
        allowed |= cc.derived_figures(self.env.words + "\n" + self.env.said)
        intents = {cc.fold(it.intent).strip(" .:;-") for it in o.items if it.intent} | {
            cc.fold(x).strip(" .:;-") for it in o.items for x in it.ideas}
        free_deck = self.env.free and o.kind == "deck"
        grams = prompt_grams(self.env.lang, free_deck=free_deck)
        own = Own(self.env.words + "\n" + self.env.said, intents)
        echoed = 0
        dropped = cuts = filled = 0
        # dates and quotations too, once there is something to check them against (a subject sheet or web facts)
        sh = self.sheet
        web_facts = any(f.n for g in gathered.values() for f in g.facts)
        # researched (found or not: with no source, only the user's words count) or with web facts
        audit = grounding.Audit() if sh is not None or web_facts else None
        corpus = grounding.Evidence("\n".join([*self.fetched, *facts_all]), self.env.words + "\n" + self.env.said,
                                    subject=sh.subject if sh is not None else "")  # fmt: skip
        for i, b in enumerate(doc["blocks"]):
            b.pop("pending", None)
            scrub(b)
            echoed += drop_echo(b, intents, grams, own)
            if o.kind == "deck":
                cuts += dedupe_visual(b)
            dropped += check_figures(b, allowed, o.kind)
            if self.own():  # Bird itself: the press kit's figure is « environ 100 fois », never a bare « 100 fois »
                from . import brand

                brand.approx(b, self.env.lang)
            if audit is not None:
                grounding.audit_block(b, corpus, self.env.words, audit)
            # Free slides have already passed the DSL's bounds. A second character /
            # bullet cap here used to delete requested details and trailing citations.
            if not free_deck:
                cuts += balance(b, o.kind)
            body = [p for p in b["parts"] if p.get("t") != "image"]
            if not body:  # a slide left empty: its facts (sourced), else what it was planned to say
                g = gathered.get(i) or Gathered()
                take = dsl.MAX_ITEMS if free_deck else 3
                pts = [f"{f.text} [{f.n}]" if f.n else f.text for f in g.facts[:take]] or o.items[i].facts[:take]
                if not pts and sh is not None and sh.found:  # the subject's checked facts, never the plan's memory
                    pts = [f"{t} [{self.sheet_n.get(n, n)}]" for n, t in grounding.lines_for(sh, b.get("title") or
                                                                                             "", 2)[1:]]  # fmt: skip
                if pts and o.kind == "deck":
                    # The gathered facts are already bounded. Keep their source markers intact.
                    items = pts if free_deck else [_s(x, POINT_CHARS) for x in pts]
                    b["parts"].insert(0, {"t": "list", "items": items, "ordered": False})
                elif pts:
                    b["parts"].insert(0, {"t": "text", "text": " ".join(pts)})
                # never the plan's intent as text (« résumer » shown as a key message, seen live): no fact, no slide
                filled += bool(pts)
        if echoed:
            self.res.repairs.append(f"{echoed} instruction echo(es) removed")
            self.res.counts["echo_removed"] = echoed
        if o.kind == "deck":
            repeated = dedupe_across(doc, own)
            if repeated:
                self.res.counts["repeated_removed"] = repeated
                self.res.repairs.append(f"{repeated} point(s) said on an earlier slide removed")
        if o.kind == "deck" and sh is not None:  # researched: a one-fact slide joins its neighbour
            thin = merge_thin(doc)
            if thin:
                self.res.counts["thin_merged"] = thin
                self.res.repairs.append(f"{thin} one-point slide(s) merged into a neighbour")
        before = len(doc["blocks"])
        doc["blocks"] = [b for b in doc["blocks"] if any(p.get("t") != "image" or p.get("media") for p in
                                                          b.get("parts") or [])] or doc["blocks"][:1]  # fmt: skip
        if len(doc["blocks"]) < before:
            self.res.counts["empty_dropped"] = before - len(doc["blocks"])
            self.res.repairs.append(f"{before - len(doc['blocks'])} empty slide(s) or section(s) dropped")
        removed = audit.removed if audit is not None else 0
        if audit is not None:
            self.res.counts.update(audit.as_dict())
            if removed:
                self.res.repairs.append(f"{removed} unsourced claim(s) removed (dates, quotations)")
        # sources: numbered by first citation, unknown numbers removed (citations.attach: a « Sources » slide for a
        # deck, footnotes for a document — the same hook any research step uses)
        from . import citations

        for b in doc["blocks"]:
            b.pop("_notes", None)
        cited = citations.attach(doc, self.sources, o.kind)
        self.res.sources = self.sources
        if sh is not None and not sh.found and not cited and doc["blocks"]:
            # written without research and nothing cited after all: the file says so (a subject search that failed
            # while the sections found and cited their own sources is no « rédigé sans recherche »: live 10/12/2026,
            # s1-t1, the warning stood above nine cited Wikipedia articles)
            first = doc["blocks"][0]
            first["parts"].insert(0, {"t": "callout", "tone": "warn", "text": grounding.notice(
                sh, self.env.lang, secure=sh.status == "unavailable" and "secure" in (self.env.unavailable or ""))})
            self.res.counts["honest_notice"] = True
        missing = sum(1 for b in doc["blocks"] for p in b["parts"] if p.get("t") == "image" and p.get("missing"))
        body = [b for b in doc["blocks"] if b.get("role") != "sources"]
        self.res.counts.update(figures_dropped=dropped, balanced=cuts, filled=filled, missing_images=missing,
                               with_visual=sum(1 for b in body if has_visual(b)), slides=len(body),
                               cited=len(cited), read=len(self.sources))  # fmt: skip
        if self.sheet is not None:
            nsrc = len(cited)
            self.step("check", "done", (f"Sources : {nsrc}" if self.fr else f"Sources: {nsrc}") + (
                (f" · {_pl(removed + dropped, 'affirmation retirée', 'affirmations retirées')}" if self.fr else
                 f" · {_pl(removed + dropped, 'claim removed', 'claims removed')}") if removed + dropped else ""))
        if full:
            bits = []
            if dropped:
                bits.append(
                    _pl(dropped, "chiffre non sourcé retiré", "chiffres non sourcés retirés")
                    if self.fr
                    else _pl(dropped, "unsourced figure removed", "unsourced figures removed")
                )
            if missing:
                bits.append(
                    _pl(missing, "image à ajouter", "images à ajouter")
                    if self.fr
                    else _pl(missing, "picture to add", "pictures to add")
                )
            if cited:
                bits.append(
                    _pl(len(cited), "source citée", "sources citées")
                    if self.fr
                    else _pl(len(cited), "source cited", "sources cited")
                )
            head = "Vérifié" if self.fr else "Checked"
            self.progress.set("check", head + (" : " if self.fr else ": ") + ", ".join(bits) if bits else
                              ("Vérifié : chiffres et visuels" if self.fr else "Checked: figures and visuals"))  # fmt: skip


def plan_sentence(o: Outline, kind: str, lang: str) -> str:
    """« Plan : une couverture et 3 diapositives, « A », « B » et « C ». » (FR) / « Outline: a cover and 3 slides,
    “A”, “B” and “C”. » (EN). Titles are quoted: they hold colons and commas of their own."""
    n = len(o.items)
    if not n:
        return ""
    fr = lang != "en"
    shown = [f"« {it.title} »" if fr else f"“{it.title}”" for it in o.items[:6]]
    if n > 6:
        names = ", ".join(shown) + (" …" if fr else "…")
    elif n > 1:
        names = ", ".join(shown[:-1]) + (" et " if fr else " and ") + shown[-1]
    else:
        names = shown[0]
    if fr:
        unit = _pl(n, "diapositive", "diapositives") if kind == "deck" else _pl(n, "section", "sections")
        # « une couverture et 3 diapositives »: the answer below counts the cover (« 4 diapositives »), so the two
        # sentences read as the same deck (live 02/12/2026: « 3 diapositives après la couverture » then « 4 »)
        return "Plan : " + ("une couverture et " if kind == "deck" else "") + f"{unit}, {names}."
    unit = _pl(n, "slide", "slides") if kind == "deck" else _pl(n, "section", "sections")
    return "Outline: " + ("a cover and " if kind == "deck" else "") + f"{unit}, {names}."


def summary(o: Outline | None, lang: str) -> list[str]:
    """Three or four readable lines of the plan for the reasoning panel (the model's own plan, nothing added)."""
    if o is None:
        return []
    fr = lang != "en"
    out = []
    if o.audience:
        out.append(("Public : " if fr else "Audience: ") + o.audience)
    if o.message:
        out.append(("Message : " if fr else "Message: ") + o.message)
    heads = " · ".join(it.title for it in o.items[:8])
    out.append((f"{len(o.items)} parties : " if fr else f"{len(o.items)} parts: ") + heads)
    return out[:4]
