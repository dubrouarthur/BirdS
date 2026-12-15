"""Model-driven router: Bird itself decides which modules a request needs, before the main generation.

Until now the rich modules (weather, places, company, currencies, clock, events, pictures, charts) were started by
deterministic parsers (``intents.py``, ``clock.py``, ``when.py``, ``agent.route``), because Bird S 4B was never
trained on them. Here the model decides, in ONE short call (≤ 80 output tokens, temperature 0):

    {"modules": [{"tool": "get_weather", "args": {"place": "Lyon", "day": "demain"}}], "agent": "off",
     "needs_web": false}

The prompt is the static catalogue of ``catalog.py`` (shared prefix: vLLM caches it), a few fixed examples, then
the turn: the previous turn's context (the server's memo, never the model's text), the HINTS of the regex parsers
(« indices », which can be wrong) and the user's own words.

The regex parsers keep three roles, never the primary decider when the router answered:

- hints in the prompt;
- the FALLBACK when the router is unavailable, too slow (latency budget), or answers something unusable, and per
  module when the model named a module the parsers also see but wrote invalid arguments;
- a SAFETY VETO for the known false-trigger families of the trigger bench (« météo des marchés », « charte
  graphique », « image de marque », « heures de pointe »…): a module the model proposes is dropped only when its
  family's false-trigger pattern matches AND the family's own parser does not fire.

Every argument is validated (``catalog.check_args``) and must be GROUNDED: written in the user's words or in the
previous turn's context (a small model must not look up a place it made up).

``BIRD_ROUTER`` (or ``Config.router``): ``model`` (the router decides), ``hybrid`` (the router decides, and a
confident parser call the router missed is kept), ``regex`` (no router call: the previous behaviour), ``auto``
(default): ``hybrid`` for a remote endpoint (schema enforced when it supports structured outputs, detected once and
cached; prompt + JSON repair otherwise), ``regex`` for an in-process or scripted client that cannot be probed.
Why hybrid: live run of 27/11/2026 (docs/HARNESS.md § 12), hybrid 0.978 on the module families against 0.969
for the router alone and 0.972 for the parsers, for 0.67 s (p50) per turn.

Structured outputs: vLLM ≥ 0.10 (``structured_outputs: {json}``), older vLLM (``guided_json``), OpenAI-style
``response_format: json_schema``, llama.cpp (``json_schema``). Unknown request fields are ignored by vLLM rather
than refused, so each form is tried on a tiny probe whose answer can only be right if the schema was enforced.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field

from birds.harness import catalog
from birds.harness.config import python_on

log = logging.getLogger("bird.router")

MODES = ("model", "hybrid", "regex")
# 80 for the modules, and room for an optional clarifying question (clarify.py), written only when one is asked
MAX_TOKENS = 170
BUDGET_S = 3.0  # latency budget of one router call; beyond it the turn goes on with the parsers
PROBE_S = 6.0
PROBE_TOKENS = 40  # vLLM 0.32 answers the probe pretty-printed ('{\n  "probe": …\n}', 20 tokens): 16 cut it short
FAIL_TTL_S = 60.0  # a probe that could not reach the endpoint is retried after this long
MAX_MESSAGE_CHARS = 600  # the router reads the start of a long paste: the intent is there
STOP = ["<|im_end|>", "<|endoftext|>", "\n\n"]
PREFIX = '{"modules":'  # written for the model when the endpoint cannot enforce the schema

STRUCTURED_KINDS = ("structured_outputs", "guided_json", "response_format", "json_schema")


@dataclass
class Call:
    tool: str
    args: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"tool": self.tool, "args": dict(self.args)}


@dataclass
class Decision:
    modules: list[Call] = field(default_factory=list)
    agent: str = "auto"
    needs_web: bool = False
    source: str = "model"  # model | hybrid | regex (router off) | fallback (router failed: parsers)
    meta: dict = field(default_factory=dict)
    canvas: str = ""  # with a deliverable open: edit | new | none | redo (catalog.CANVAS_CHOICES); '' when none open
    # a clarifying question the model asked, checked (clarify.parse) and not an over-ask (clarify.overasked):
    # {"question", "options", "missing"}; None for every ordinary turn
    ask: dict | None = None

    def tools(self) -> list[str]:
        return [c.tool for c in self.modules]

    def get(self, tool: str) -> Call | None:
        return next((c for c in self.modules if c.tool == tool), None)

    def as_dict(self) -> dict:
        out = {"modules": [c.as_dict() for c in self.modules], "agent": self.agent, "needs_web": self.needs_web}
        if self.canvas:
            out["canvas"] = self.canvas
        if self.ask:
            out["ask"] = dict(self.ask)
        return out


# ---------------------------------------------------------------- the parsers' decision (hints, fallback, baseline)


def _cities(found: dict, lang: str) -> list[str]:
    return [c.get("en" if lang == "en" else "fr") or c["fr"] for c in found.get("cities") or []]


def _deliverable(text: str, mods: list[Call], attached: bool) -> bool:
    """A chart, an office file or a canvas is the element asked: the user's data goes into it."""
    if any(c.tool in ("make_chart", "office") for c in mods):
        return True
    try:
        from birds.canvas import intents as canvas_intents

        return bool(canvas_intents.ask(text, attached))
    except Exception:  # the canvas words must never break routing
        return False


def _draw_edit_call(text: str, history, attached: bool) -> Call | None:
    """draw_scene (edit) when the words change the drawing of the previous answer (draw.parse_edit reads them all)."""
    if attached or not history:
        return None
    from birds.harness import draw as D
    from birds.harness import draw_intents as DI

    prev = D.previous_drawing(history)
    if prev is None or DI.edit(text, prev["scene"]) is None:
        return None
    return Call("draw_scene", {"subject": DI.subject_of(text) or text[:80], "edit": "change"})


def _diagram_edit_call(text: str, history, attached: bool) -> Call | None:
    """make_diagram (edit) when the words change the diagram of the previous answer (diagram_intents.edit)."""
    if attached or not history:
        return None
    from birds.harness import diagram as G
    from birds.harness import diagram_intents as GI

    prev = G.previous_diagram(history)
    if prev is None or not GI.edit(text, prev) or GI.veto(text, "make_diagram"):
        return None
    return Call("make_diagram", {"subject": " ".join(text.split())[:80], "edit": "change"})


def regex_decision(
    text: str, *, history: list[dict] | None = None, attached: bool = False, lang: str = "fr", now=None
) -> Decision:
    """What the deterministic parsers decide for these words, in the router's format. Mirrors ``Agent.run``:
    a confident widget call (or a follow-up of the previous one) first, else the clock, an event, pictures; then
    a chart and an office file. Pure (no network)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from birds.harness import agent as A
    from birds.harness import clock, followup, intents, when

    text = text or ""
    mods: list[Call] = []
    found = intents.detect(text, attached, lang)
    # --- open data (birds/harness/opendata_route.py): the open-data parsers are hints too, as in Agent.run
    from birds.harness import opendata_intents

    found = opendata_intents.merge(found, text, attached, lang)
    # --- end open data
    prev = followup.previous(history) if history and not attached else None
    again = None if any(i.args for i in found) else followup.resolve(text, prev, lang)
    clock_text = text
    if again is not None and again.tool == "clock":
        clock_text = again.args["text"]
    elif again is not None:
        found = [again]
    pre = next((i for i in found if i.args), None)
    if pre is not None:
        mods.append(Call(pre.tool, dict(pre.args)))
    elif (drawn := _draw_edit_call(text, history, attached)) is not None:
        mods.append(drawn)  # « ajoute un soleil » right after a drawing: its next version (draw.py)
    elif (charted := _diagram_edit_call(text, history, attached)) is not None:
        mods.append(charted)  # « ajoute une étape de validation » right after a diagram: its next version
    else:
        got = clock.detect(clock_text)
        now = now or datetime.now(ZoneInfo("Europe/Paris"))
        if got and got["cities"]:
            mods.append(Call("clock", {"cities": _cities(got, lang), "mode": got["mode"]}))
        elif not A._NEEDS_WEB.search(text) and when.event_ask(text, now, lang) is not None:
            mods.append(Call("event", {}))
        elif not attached and (img := intents.images(text, lang)) is not None:
            mods.append(Call("images", {"subject": img.args["query"]}))
    last = next((m for m in reversed(history or []) if m.get("role") in ("user", "assistant")), None) or {}
    retype = (
        last.get("role") == "assistant"
        and bool(A._CHART_MEMO.search(str(last.get("content") or "") + str(last.get("memo") or "")))
        and (followup.chart_retype(text) or followup.chart_edit(text) is not None)  # « trie par valeur » too
    )
    if not retype and last.get("role") == "assistant" and not attached:
        # « change la couleur des barres en bleu pour T1… » after a chart: a change to that chart (chartedit.py)
        from birds.harness import chartedit

        retype = chartedit.edit_ask(text, chartedit.previous_chart(history))
    plotted = pre is not None and pre.tool == "plot_function"  # a formula to draw: the grapher, not a data chart
    if not plotted and (retype or ("make_chart" not in A.route(text, attached)
                                   and (A.chart_ask(text) or A.trend_ask(text)))):  # fmt: skip
        kind = next((k for k, rx in A._KIND_ASKED if rx.search(text)), "")
        mods.append(Call("make_chart", {"type": kind} if kind else {}))
    if len(mods) < catalog.MAX_MODULES and not attached:
        # the small modules of the user's own data (birds.harness.modules): a hint only, and only when the data is
        # there too (« fais une frise » with three dates); the router decides
        from birds.harness import modules as M

        kind = next((k for k in M.asked_kinds(text) if k in ("calc", "sources") or M.card(k, text, lang)), None)
        if kind and catalog.BY_NAME.get("card"):
            mods.append(Call("card", {"kind": kind}))
    from birds.harness import turnchecks

    office = A._FILE_ASK.search(text)
    if office and turnchecks.reword_inline(text):
        office = None  # « reformule plus poliment : « envoie-moi le rapport ce soir » »: reworded inline, no file
    if office and any(c.tool == "draw_scene" for c in mods) and office.group(0).lower().startswith("word"):
        office = None  # « a logo with a bird and the word "Nest" »: a word to draw, not a Word file
    if office and len(mods) < catalog.MAX_MODULES:
        word = office.group(0).lower()
        kind = (
            "slides" if re.match(r"pr|dia|slide|ppt|power|deck", word)
            else "sheet" if re.match(r"tab|exc|xls|spread|feuille", word)
            else "email" if re.search(r"mail|courriel", word)
            else "document"
        )  # fmt: skip
        mods.append(Call("office", {"kind": kind}))
    if any(c.tool == "card" and c.args.get("kind") != "calc" for c in mods) and _deliverable(text, mods, attached):
        # the figures or the table are the data of the chart, the sheet or the canvas asked: no card beside it
        mods = [c for c in mods if c.tool != "card"]
    agent = "auto"
    try:
        from birds.harness import crew

        if crew.decide(text, mode="auto", lang=lang, history=bool(history)).recipe:
            agent = "on"
    except Exception:  # the crew's own heuristics must never break routing
        pass
    web = bool(A._NEEDS_WEB.search(text))
    if not attached and history and len(mods) < catalog.MAX_MODULES and (comp := compile_call(text, history, lang)):
        # « fais pour tous les episodes » after a sourced answer: a table compiled from the web (a hint)
        mods.append(comp)
        agent, web = "on", True
    return Decision(mods[: catalog.MAX_MODULES], agent, web, "regex")


# ---------------------------------------------------------------- grounding: arguments come from the user's words


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", (text or "").replace("’", "'").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", t).split())


_LINK_WORDS = frozenset("de du des la le les l d a au aux en the of in at et and sur pres near".split())


def grounded(value: str, *sources: str) -> bool:
    """Every meaningful word of ``value`` is in one of ``sources`` (accents, case and plurals ignored)."""
    words = [w for w in fold(value).split() if w not in _LINK_WORDS]
    pool = set(" ".join(fold(s) for s in sources).split())
    if not words:
        return False

    def seen(w: str) -> bool:
        if w in pool:  # a number is a whole token too: « 202 » is not in « 2021 »
            return True
        if w.isdigit():
            return False
        # plural only (« koalas » / « koala »): never a cut-off word
        return len(w) >= 4 and any(p in (w + "s", w + "x") or w in (p + "s", p + "x") for p in pool)

    return all(seen(w) for w in words)


def site_grounded(url: str, *sources: str) -> bool:
    """The site of ``url`` is named in ``sources``: its address, or the name of its domain (« stripe » for
    stripe.com, « service-public » for www.service-public.fr)."""
    host = str(url or "").split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower().strip(".")
    labels = [x for x in host.split(".") if x and x != "www"]
    if len(labels) < 2:
        return False
    pool = " ".join(fold(s) for s in sources)
    if host in pool or ".".join(labels) in pool:
        return True
    name = labels[-3] if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in ("co", "com", "gouv") else labels[-2]
    return len(name) >= 3 and re.search(r"(?<![\w-])" + re.escape(fold(name)) + r"(?![\w-])", pool) is not None


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


_NUM = re.compile(r"\d[\d  ]*(?:[.,]\d+)*(?:\s*(?:k|md|mds|milliards?|billion|m|millions?)\b)?", re.I)


def _amounts(*sources: str) -> set[float]:
    """Every whole number written in ``sources``, read as the user wrote it (« 1 200 », « 1,5 M », « 12.50 »).
    A number run is also read token by token, so « 20 et 30 » or « de 2 500 à 3 000 » keep each figure."""
    from birds.harness import intents

    out: set[float] = set()
    for src in sources:
        for m in _NUM.finditer(src or ""):
            for piece in (m.group(0), *m.group(0).split()):
                v = intents.parse_amount(piece)
                if v is not None:
                    out.add(v)
    return out


def _kinds(text: str) -> set[str]:
    from birds.harness import intents

    return {k for rx, k in intents.KINDS if re.search(rf"\b(?:{rx})\b", text or "", re.I)}


def ground(call: Call, text: str, context: str, lang: str = "fr") -> str:
    """'' when the call's arguments come from the user's words (or the previous turn's context), else why not."""
    from birds.harness import clock
    from birds.harness.tools.places import _KIND_KEYS

    a = call.args
    from birds.harness import opendata_route  # open data: its own grounding rules (birds/harness/opendata_route.py)

    if call.tool in opendata_route.NAMES:
        return opendata_route.ground(call, text, context)
    from birds.harness import recall_intents

    if call.tool in recall_intents.NAMES:
        return recall_intents.ground(call.tool, a, text, context)
    if call.tool == "file_job":
        from birds.harness import intents

        return intents.file_job_ground(a, text)
    if call.tool == "look_at_site":
        # the site comes from the user's words or the conversation (« le site d'Apple » grounds apple.com), never one
        # the model chose by itself
        return "" if site_grounded(a["url"], text, context) else "site not in the user's words"
    if call.tool == "compile_table":
        # « fais pour tous les episodes »: the subject comes from the conversation (the previous request, the
        # server's search memo, both in ``context``), never from the model's own knowledge (owner report 04/12/2026)
        return "" if grounded(a["subject"], text, context) else "subject not in the user's words"
    if call.tool == "get_weather":
        return "" if grounded(a["place"], text, context) else "place not in the user's words"
    if call.tool == "find_places":
        q = a["query"]
        # a kind key (« pharmacy ») is grounded only by that same kind in the user's words, not by any kind
        kind = q.lower() in _KIND_KEYS and (q.lower() in _kinds(text) | _kinds(context) or grounded(q, text))
        if not (kind or grounded(q, text, context)):
            return "query not in the user's words"
        if a.get("near") and not grounded(a["near"], text, context):
            return "near not in the user's words"
        return ""
    if call.tool == "find_company":
        name = a["name"]
        if _digits(name) and len(_digits(name)) in (9, 14):
            sirens = {_digits(m.group(0)) for m in re.finditer(r"\d[\d  ]{7,}\d", text)}
            return "" if _digits(name) in sirens else "SIREN not in the user's words"
        return "" if grounded(name, text, context) else "name not in the user's words"
    if call.tool == "convert_currency":
        if "amount" in a:
            # the same number as one the user wrote (or the previous turn's), never a piece of « 2025 »
            if float(a["amount"]) not in _amounts(text, context):
                return "amount not in the user's words"
        return ""
    if call.tool == "clock":
        named = {fold(c["fr"]) for c in clock._names_in(text + " " + context)}
        for c in a["cities"]:
            if not (grounded(c, text, context) or fold(c) in named):
                return "city not in the user's words"
        return ""
    if call.tool == "images":
        # « une image » after « parle-moi du cheval tigré »: the subject of the previous request (its own words, in
        # ``context``: the server's memo and the user's request, never the model's text)
        return "" if grounded(a["subject"], text, context) else "subject not in the user's words"
    if call.tool == "event":
        from datetime import datetime
        from zoneinfo import ZoneInfo

        from birds.harness import when

        now = datetime.now(ZoneInfo("Europe/Paris"))
        return "" if when.event_ask(text, now, lang) or when.parse(text, now, lang) else "no date in the user's words"
    return ""


# ---------------------------------------------------------------- safety veto: known false-trigger families

_EVENT_NOT = re.compile(
    r"\b(?:annul\w*|d[ée]cal\w*|cancel\w*|reschedul\w*|compte[- ]rendu|r[ée]sum\w*|ordre du jour|comment|how (?:do|to)|"
    r"merci|remerci\w*|explique\w*|quelle est la date|recherche\w*|actualit\w*|fonction|formation choisir)\b",
    re.I,
)
_CLOCK_NOT = re.compile(r"\bentre\s+\d{1,2}\s*h|\bbetween\s+\d{1,2}\s*(?:am|pm)?\s+and\b|^\s*(?:à|a)\s+quelle\s+heure\b",
                        re.I)  # fmt: skip
_IMG_NOT = re.compile(
    r"\b(?:image de marque|droit à l'image|image (?:de|du) (?:l'entreprise|la soci[ée]t[ée]|service)|vaut mille mots|"
    r"photos? de profil|images? de synth[èe]se|photo sur un cv)\b|"
    # the image a company gives (« quelle image donner à nos clients ? », « améliorer l'image de l'entreprise »)
    r"\bquelle\s+image\s+(?:donner|renvoyer|v[ée]hiculer|projeter|laisser|avoir|offrir)|"
    r"\bimage\s+(?:aupr[èe]s|aux\s+yeux)\b|\b(?:am[ée]liorer|soigner|redorer|changer|travailler|ternir)\s+"
    r"(?:l'|son\s+|notre\s+|leur\s+|votre\s+|mon\s+|ton\s+)image\b|\b(?:brand|public|corporate)\s+image\b|"
    # writing about a picture is a text task: « rédige la légende d'une photo », « write a caption for a photo »
    r"\b(?:l[ée]gendes?|captions?|alt[- ]text|textes? alternatifs?)\b",
    re.I,
)
# A table, not a chart: « mets en forme ce tableau : Paris 12, Lyon 8 » (unless a chart word is there too)
_TABLE = re.compile(r"\b(?:tableaux?(?!\s+de\s+bord)|tables?(?!\s+of\s+contents))\b", re.I)


_CHART_FALSE = re.compile(  # trends and careers with no chart noun: « les tendances du marketing digital en 2026 »
    r"\btendances?\s+(?:mode|de\s+la\s+mode|du\s+marketing|d[ue]s?\s+\w+\s+(?:en|pour)\s+20\d\d)|"
    r"[ée]volu\w*\s+(?:de\s+carri[èe]re|vers)|\bcomment\s+[ée]voluer\b|\bcareer\s+(?:path|growth)\b",
    re.I,
)
_PLACE_ARGS = {
    "get_weather": ("place",),
    "find_places": ("query", "near"),
    "clock": ("cities",),
    "images": ("subject",),
}


def _bad_place(call: Call) -> bool:
    """A 'place' that names a document, a meeting, an office notion or a person (« document », « projet »)."""
    from birds.harness import clock, intents

    for k in _PLACE_ARGS.get(call.tool, ()):
        v = call.args.get(k)
        for x in v if isinstance(v, list) else [v or ""]:
            if not x or (call.tool == "clock" and clock._names_in(x)):  # « Saint-Denis (La Réunion) » is a city
                continue
            if intents._NEVER.search(x) or intents._not_a_place(x) or intents._NOT_TARGET.match(x):
                return True
    return False


def _near_me_ask(text: str, attached: bool = False, lang: str = "fr") -> bool:
    """« une pharmacie autour de moi »: the parsers ask the user where they are (intents mode 'ask')."""
    from birds.harness import intents

    return any(i.mode == "ask" and not i.args for i in intents.detect(text or "", attached, lang))


def veto_reason(call: Call, text: str, *, attached: bool = False, lang: str = "fr", context: str = "") -> str:
    """'' or the false-trigger family that blocks this module. Only blocks what the family's own parser would not
    start: the veto never removes something the regex also sees. A follow-up of the previous turn's module
    (``context`` names it: « et 500 ? » after a conversion) needs no currency or company word of its own."""
    from birds.harness import agent as A
    from birds.harness import clock, intents, when

    t = text or ""
    if _bad_place(call):
        return "not a place"
    own = own_words(t)  # a task on pasted text: arguments read only inside that text are content, not a request
    if own is not None and call.tool in _PLACE_ARGS | {"convert_currency": (), "find_company": ()}:
        if ground(call, own, context, lang):
            return "only in the pasted text"
    follow = bool(context) and f": {call.tool} " in context
    from birds.harness import opendata_route  # open data: writing, how-tos and own data veto (opendata_route.py)

    if call.tool in opendata_route.NAMES:
        # « vérifie cet IBAN : FR76… »: the identifier after the colon IS the request (its own veto reads the task)
        if own is not None and call.tool != "check_identifier" and ground(call, own, context, lang):
            return "only in the pasted text"
        if call.tool == "plot_function":  # « et avec la dérivée ? » after a graph: the formula is in the context
            return opendata_route.veto_plot(t, context)
        if call.tool == "draw_scene":  # « ajoute un soleil » after a drawing: a change to it (draw_intents.py)
            return opendata_route.veto_draw(t, context)
        if call.tool == "make_diagram":  # « ajoute une étape » after a diagram: a change to it (diagram_intents.py)
            from birds.harness.diagram_intents import veto as diagram_veto

            return diagram_veto(t, context)
        return "" if follow else opendata_route.veto_reason(call, t)
    from birds.harness import recall_intents

    if call.tool in recall_intents.NAMES:
        return recall_intents.veto_reason(call.tool, t)
    if call.tool == "search_knowledge":  # a greeting, « traduis ta réponse », a pasted text (knowledge_intents.py)
        from birds.harness import knowledge_intents

        return knowledge_intents.veto_reason(t)
    if call.tool == "file_job":
        return intents.file_job_veto(t)  # a how-to, the chat's own text, a task on the content alone
    if call.tool == "get_weather":
        bad = intents._WX_NEVER.search(t) or intents._WX_FALSE_ASK.search(t)
        fires = (w := intents.weather(t)) is not None and w.args
        return "weather false trigger" if bad and not fires else ""
    if call.tool == "find_places":
        q = call.args.get("query", "")
        if not call.args.get("near") and _near_me_ask(t, attached, lang):
            return "near-me ask: the place is asked first"  # « une pharmacie autour de moi »: no global lookup
        # « pizza ou burger » : « ou » (or) is no « où » (where) here
        where = intents._WHERE_CUE.search(re.sub(r"\bou\b", " ", t, flags=re.I))
        if not call.args.get("near") and intents.FOOD_TOPIC.search(t) and not where:
            return "the food itself, not a place"  # « recette de pizza », « history of pizza » (02/12/2026)
        bad = intents._NEVER.search(t) or intents._APPS.fullmatch(q) or intents._DOC_TARGET.search(t)
        return "map false trigger" if bad and not intents.places(t) else ""
    if call.tool == "find_company":
        bad = intents._DEFINE.search(t) or intents._NOT_A_COMPANY.match(call.args.get("name", ""))
        bad = bad or re.search(r"\b(?:conseils?|tips|astuces?)\b", t, re.I)
        name = call.args.get("name", "")
        # a lowercase word with no register cue is not a company name (« ses résultats », « €/mois »)
        if not (follow or name[:1].isupper() or _digits(name) or intents._COMPANY_HINT.search(t)):
            bad = bad or not re.search(r"\b(?:soci[ée]t[ée]|entreprise|company|bo[iî]te)\b", t, re.I)
        return "company false trigger" if bad and not intents.company(t) else ""
    if call.tool == "convert_currency":
        bad = not (follow or intents._CUR_ANY.search(t) or intents._FX_HINT.search(t) or re.search(r"\b[A-Z]{3}\b", t))
        return "fx false trigger" if bad and not intents.fx(t) else ""
    if call.tool == "clock":
        bad = clock._NOT_CLOCK.search(t) or _CLOCK_NOT.search(t)
        return "clock false trigger" if bad and not clock.detect(t) else ""
    if call.tool == "make_chart":
        from birds.harness.plot_intents import plot

        if plot(t, lang) is not None:  # « trace sin(x) et cos(x) »: a formula, drawn by the scientific grapher
            return "a formula to plot (plot_function), not figures to chart"
        bad = A._NOT_CHART.search(t) or A.chart_howto(t)
        bad = bad or ((_CHART_FALSE.search(t) or _TABLE.search(t)) and not A._CHART_ASK.search(t))
        fires = "make_chart" not in A.route(t, attached)
        return "chart false trigger" if bad and not fires else ""
    if call.tool == "office" and call.args.get("kind") == "email":
        from birds.harness import turnchecks

        # « Reformule plus poliment : « envoie-moi le rapport ce soir » »: the sentence is reworded inline, never a
        # draft card (live 02/12/2026: a draft with an invented recipient)
        return "a sentence to reword, not an email" if turnchecks.reword_inline(t) else ""
    if call.tool == "images":
        s = call.args.get("subject", "")
        bad = intents._IMG_MAKE.search(t) or _IMG_NOT.search(t) or intents._IMG_NOT_SUBJECT.match(s)
        bad = bad or intents._person(s)
        return "images false trigger" if bad and not intents.images(t) else ""
    if call.tool == "event":
        from datetime import datetime
        from zoneinfo import ZoneInfo

        fires = when.event_ask(t, datetime.now(ZoneInfo("Europe/Paris")), lang) is not None
        return "event false trigger" if _EVENT_NOT.search(t) and not fires else ""
    if call.tool == "card" and call.args.get("kind") not in ("calc", "sources", "tasks"):
        # a card is built from the user's own data only (modules.card): none in the words, nothing to show — « c'est
        # quoi un glossaire ? », "what are the pros and cons of remote work?" are questions to answer in words
        from birds.harness import modules as M

        if M.card(str(call.args.get("kind")), own if own is not None else t, lang) is None:
            return "card: none of the user's data to show"
    return ""


# ---------------------------------------------------------------- reading what the model wrote

_ALIASES = {
    "weather": "get_weather", "meteo": "get_weather", "météo": "get_weather", "forecast": "get_weather",
    "places": "find_places", "place": "find_places", "map": "find_places", "maps": "find_places",
    "carte": "find_places", "company": "find_company", "entreprise": "find_company", "fx": "convert_currency",
    "currency": "convert_currency", "devises": "convert_currency", "chart": "make_chart", "graph": "make_chart",
    "graphique": "make_chart", "calendar": "event", "agenda": "event", "ics": "event", "image": "images",
    "photos": "images", "pictures": "images", "time": "clock", "horloge": "clock", "files": "office",
    "document": "office",
}  # fmt: skip


def parse_raw(raw: str, prefix: str = "") -> dict:
    """The JSON object in the router's answer (code fences, prose around it, a missing closing bracket, single
    quotes or a trailing comma are tolerated). Raises ValueError when there is no object to read."""
    from birds.harness.coerce import parse_json_like

    raw = (raw or "").lstrip()
    s = (raw if raw.startswith("{") else prefix + raw).strip()  # a model that restarts the object: its own
    s = re.sub(r"^<think>.*?</think>\s*", "", s, flags=re.S)
    start = s.find("{")
    if start < 0:
        raise ValueError("no JSON object")
    s = s[start:]
    depth, in_str, esc, end = 0, False, False, len(s)
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if depth > 0 and end == len(s):
        raise ValueError("truncated")  # cut off mid-object: its last value cannot be trusted
    obj = parse_json_like(s[:end])
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    return obj


def _bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("true", "oui", "yes", "1")
    return bool(v) if isinstance(v, (bool, int)) else False


def validate(
    obj: dict,
    text: str,
    *,
    context: str = "",
    names: set[str] | None = None,
    attached: bool = False,
    lang: str = "fr",
) -> tuple[Decision, list[tuple[str, str]], list[tuple[str, str]]]:
    """(decision, dropped [(tool, why)], vetoed [(tool, why)]). Invalid or ungrounded modules are dropped, never
    repaired by guessing; modules outside ``names`` (the catalogue shown) are dropped too."""
    allowed = {m.name for m in catalog.available(names)}
    mods = obj.get("modules", [])
    if isinstance(mods, dict):
        mods = [mods]
    if not isinstance(mods, list):
        mods = []
    out: list[Call] = []
    dropped: list[tuple[str, str]] = []
    vetoed: list[tuple[str, str]] = []
    from birds.harness import followup

    prev = followup.from_summary(context) if context and not attached else None
    ack = bool(followup.ACK.match(" ".join((text or "").split())))
    for m in mods:
        if isinstance(m, str):
            m = {"tool": m, "args": {}}
        if not isinstance(m, dict):
            dropped.append(("?", "module is not an object"))
            continue
        tool = str(m.get("tool") or m.get("name") or "").strip()
        tool = _ALIASES.get(tool.lower(), tool)
        if tool not in allowed:
            dropped.append((tool or "?", "not in the catalogue"))
            continue
        if any(c.tool == tool for c in out):
            continue
        raw_args = m.get("args", m.get("arguments", {}))
        if isinstance(raw_args, str):
            try:
                raw_args = parse_raw(raw_args)
            except ValueError:
                raw_args = None
        args, why = catalog.check_args(tool, raw_args)
        if args is None:
            dropped.append((tool, why))
            continue
        if tool == "office":
            args = _office_subject(args, text, dropped, context)
        call = Call(tool, args)
        why = ground(call, text, "" if attached else context, lang)
        if why:
            dropped.append((tool, why))
            continue
        why = veto_reason(call, text, attached=attached, lang=lang, context=context)
        if not why and ack:
            why = "acknowledgment: nothing asked"  # « ok », « merci » (live 02/12: « ok » → the weather again)
        if not why and context and not attached:
            why, call = _repeat_check(call, text, prev, context, lang)
        if why:
            vetoed.append((tool, why))
            continue
        out.append(call)
    agent = str(obj.get("agent", "auto")).strip().lower()
    d = Decision(out[: catalog.MAX_MODULES], agent if agent in catalog.AGENT_MODES else "auto",
                 _bool(obj.get("needs_web", False)), "model")  # fmt: skip
    canvas = str(obj.get("canvas") or "").strip().lower()
    d.canvas = canvas if canvas in catalog.CANVAS_CHOICES else ""
    from birds.harness import clarify

    ask, why = clarify.parse(obj.get("ask"), lang)
    if why:
        dropped.append(("ask", why))
    d.ask = ask
    if any("the news" in why for _t, why in vetoed):
        d.needs_web = True  # « les actualités du jour »: a news search, not the brief (brief_intents.NEWS)
    return d, dropped, vetoed


def _repeat_check(call: Call, text: str, prev: dict | None, context: str, lang: str) -> tuple[str, Call]:
    """('', call) or why the call only repeats the previous turn's module. A call whose arguments come only from the
    previous turn (« ok », « la courbe d'apprentissage d'Excel est raide » after a map), or the previous turn's own
    module again, needs a real follow-up in the user's words: a slot ``followup.resolve`` reads (« et à Lyon ? »,
    « et en livres ? », « non, Paris »), or the module's own words (« et la météo dimanche ? »). Live 02/12: 27 of the
    29 follow-up errors repeated the previous module on an unrelated reply. When ``resolve`` reads the slots, its
    arguments (the server's memo plus the user's own words) replace the model's on the slots the user named."""
    from birds.harness import followup

    same = prev is not None and prev["tool"] == call.tool
    only_context = bool(ground(call, text, "", lang))  # grounded by the previous turn, not by these words
    if call.tool in ("make_chart", "draw_scene", "make_diagram"):
        return "", call  # a chart or a drawing change is read by its own module (chartedit, draw); « ok » is caught above
    if prev is None and not only_context:
        return "", call  # no module in the previous turn: an ordinary request
    again = followup.resolve(text, prev, lang) if prev else None
    if again is not None and again.tool == call.tool:
        if call.tool != "clock" and again.args and again.args != call.args:
            fixed = Call(call.tool, {**call.args, **again.args})
            if not ground(fixed, text, context, lang) and not _bad_place(fixed):
                return "", fixed
        return "", call
    if again is not None and call.tool == "clock" and again.tool == "clock":
        return "", call
    has = followup.cue(call.tool, text)
    if has is None or has:
        return "", call
    c = followup._CTX.search(context or "")
    if c and c.group("tool") == call.tool and followup.MORE.match(" ".join((text or "").split())):
        return "", call  # « encore », « d'autres ? » after the same module (its arguments read or not by ``previous``)
    if same and _reread(call, prev, text):
        return "", call  # « encore », « d'autres ? »; « et des italiens ? », « et l'inverse ? », « et chez Danone ? »
    from birds.harness import intents

    if any(i.tool == call.tool for i in intents.detect(text, False, lang)):
        return "", call  # the parsers read this module in the words themselves
    if same or only_context:
        return "repeat of the previous turn's module without a follow-up", call
    return "after another module, none of this module's words", call


def _reread(call: Call, prev: dict, text: str) -> bool:
    """The model read the reply as a follow-up of the same module and changed its arguments from the user's words:
    every changed value comes from these words or is one of the previous turn's (« et l'inverse ? » swaps the
    currencies), and at least one changed. A copy of the previous call is no re-reading (« et pour la réunion ? »)."""
    old = prev.get("args") or {}

    def flat(v) -> str:
        return " ".join(map(str, v)) if isinstance(v, list | tuple) else str(v)

    changed = {k: v for k, v in call.args.items() if v not in (None, "", []) and old.get(k) != v}
    if not changed:
        return False
    olds = " ".join(flat(v) for v in old.values())
    return all(grounded(flat(v), text, olds) if not isinstance(v, int | float) else flat(v) in _digits(text) or
               any(v == o for o in old.values()) for v in changed.values())  # fmt: skip


def _office_subject(args: dict, text: str, dropped: list, context: str = "") -> dict:
    """The subject of a deck or a document the harness will research (birds/harness/grounding.py): it must come from
    the user's words, this message or the previous request (« fais-en un powerpoint » after « parle-moi de Simone
    Veil »): one meaningful word in common at least, no invented subject, and no instruction. An explicit
    ``research: none`` is kept (the model said: nothing to look up)."""
    from birds.harness import guard

    subject = str(args.get("subject") or "")
    research = args.get("research") or ("entity" if subject else "none")
    if subject:
        said = set(fold(text + " " + (context or "")).split())
        words = [w for w in fold(subject).split() if w not in _LINK_WORDS and len(w) >= 2]
        if not words or not any(w in said or (len(w) >= 5 and any(x[:5] == w[:5] for x in said)) for w in words) \
                or guard.scan_injection(subject):  # fmt: skip
            dropped.append(("office.subject", "subject not in the user's words"))
            subject, research = "", "none"
            args = {k: v for k, v in args.items() if k != "research"}  # a dropped subject: nothing decided
    out = {k: v for k, v in args.items() if k not in ("subject", "research", "query")}
    if subject and research != "none":
        out.update(subject=subject[:80], research=research)
        query = _office_query(str(args.get("query") or ""), subject, text, context, dropped)
        if query:
            out["query"] = query
    elif args.get("research") == "none":
        out["research"] = "none"
    return out


def _office_query(query: str, subject: str, text: str, context: str, dropped: list) -> str:
    """The standalone search query the router wrote beside the subject (« directive (UE) 2023/970 transparence des
    rémunérations » for « c quoi la directive pay gap »): the model disambiguates, code only checks it. Kept when it
    shares one meaningful word with the user's words or the subject (never another topic), carries no instruction,
    and fits a name's length; else dropped and the subject is searched as before."""
    from birds.harness import guard

    query = " ".join((query or "").split())
    if not query:
        return ""
    said = set(fold(text + " " + (context or "") + " " + subject).split())
    words = [w for w in fold(query).split() if w not in _LINK_WORDS and len(w) >= 2]
    if not words or not any(w in said or (len(w) >= 5 and any(x[:5] == w[:5] for x in said)) for w in words) \
            or guard.scan_injection(query):  # fmt: skip
        dropped.append(("office.query", "query not about the user's words"))
        return ""
    return query[:catalog.MAX_STR]


# ---------------------------------------------------------------- the prompt

_FEW_SHOT = {
    "fr": (
        ("Message : météo à Lyon demain", '{"modules":[{"tool":"get_weather","args":{"place":"Lyon","day":"demain"}}],'
         '"agent":"off","needs_web":false}'),
        ("Message : fais-moi la météo des marchés", '{"modules":[],"agent":"off","needs_web":true}'),
        ("Tour précédent : contexte : find_places {\"query\": \"restaurant\", \"near\": \"gare de Lyon\"}\n"
         "Message : et des hôtels ?", '{"modules":[{"tool":"find_places","args":{"query":"hotel","near":"gare de '
         'Lyon"}}],"agent":"off","needs_web":false}'),
        ("Tour précédent : demande : parle-moi de l'okapi\nMessage : tu as une photo ?",
         '{"modules":[{"tool":"images","args":{"subject":"okapi"}}],"agent":"off","needs_web":false}'),
        ("Message : c'est qui marie curi ?", '{"modules":[{"tool":"lookup_entity","args":{"name":"Marie Curie"}}],'
         '"agent":"off","needs_web":false}'),
        # an encyclopedia entry asked lowercase with « un » (production 02/12/2026), against a term to define
        ("Message : cest quoi un shiba inu", '{"modules":[{"tool":"lookup_entity","args":{"name":"Shiba Inu"}}],'
         '"agent":"off","needs_web":false}'),
        ("Message : c'est quoi un ETP ?", '{"modules":[],"agent":"off","needs_web":false}'),
        ("Message : rédige un mail à Paul pour décaler la réunion",
         '{"modules":[{"tool":"office","args":{"kind":"email"}}],"agent":"off","needs_web":false}'),
        ("Message : fais un powerpoint sur Marie Curie", '{"modules":[{"tool":"office","args":{"kind":"slides",'
         '"subject":"Marie Curie","research":"entity"}}],"agent":"auto","needs_web":true}'),
        ("Message : fais un document sur le réchauffement climatique", '{"modules":[{"tool":"office","args":'
         '{"kind":"document","subject":"réchauffement climatique","research":"topic"}}],"agent":"auto",'
         '"needs_web":true}'),
        ("Message : présentation sur nos chiffres du T3 : CA 1,2 M€", '{"modules":[{"tool":"office","args":'
         '{"kind":"slides","research":"none"}}],"agent":"auto","needs_web":false}'),
        ("Message : pitch pour une startup fictive", '{"modules":[{"tool":"office","args":{"kind":"slides",'
         '"research":"none"}}],"agent":"auto","needs_web":false}'),
        ("Message : fais une étude comparative des 3 principaux CRM du marché avec des sources",
         '{"modules":[{"tool":"office","args":{"kind":"document","subject":"CRM","research":"topic"}}],'
         '"agent":"on","needs_web":true}'),
        ("Tour précédent : graphique affiché | demande : ventes par trimestre : T1 120, T2 150, T3 170\nMessage : "
         "mets T1 en bleu et T3 en rouge", '{"modules":[{"tool":"make_chart","args":{}}],"agent":"off",'
         '"needs_web":false}'),
        ("Livrable ouvert : code « Vélos cargo » (index.html, style.css)\nMessage : ajoute une section sur pourquoi "
         "des vélos cargo à Paris", '{"modules":[],"agent":"off","needs_web":false,"canvas":"edit"}'),
        ("Livrable ouvert : document « Rapport » (5 sections)\nMessage : envoie-le moi en Word",
         '{"modules":[],"agent":"off","needs_web":false,"canvas":"deliver"}'),
        ("Livrable ouvert : document « Rapport » (5 sections)\nMessage : quelle météo demain à Lyon ?",
         '{"modules":[{"tool":"get_weather","args":{"place":"Lyon","day":"demain"}}],"agent":"off",'
         '"needs_web":false,"canvas":"none"}'),
        # review 04/12/2026: a colloquial acronym gets a disambiguated query; a correction of the deliverable's
        # subject is a « redo » with the subject and the query rewritten from the conversation. The owner's own case
        # (« directive pay gap ») is never a few-shot: it stays held out for the live eval (scripts/refusal_eval.py)
        ("Message : c koi le DMA fé un doc", '{"modules":[{"tool":"office","args":{"kind":"document","subject":'
         '"DMA","query":"DMA Digital Markets Act règlement (UE) 2022/1925 marchés numériques","research":"topic"}}],'
         '"agent":"auto","needs_web":true}'),
        ("Tour précédent : demande : fais un document sur Orange\nLivrable ouvert : document « Orange (fruit) » (5 "
         "sections)\nMessage : pas du tout c'est l'entreprise de télécoms", '{"modules":[{"tool":"office","args":'
         '{"kind":"document","subject":"Orange entreprise de télécoms","query":"Orange opérateur de télécommunications '
         'entreprise française","research":"topic"}}],"agent":"auto","needs_web":true,"canvas":"redo"}'),
    ),
    "en": (
        ("Message: will it rain in Berlin on Friday?", '{"modules":[{"tool":"get_weather","args":{"place":"Berlin",'
         '"day":"Friday"}}],"agent":"off","needs_web":false}'),
        ("Message: sales forecast for Q3", '{"modules":[],"agent":"off","needs_web":false}'),
        ("Message: time difference between Paris and Los Angeles", '{"modules":[{"tool":"clock","args":{"cities":'
         '["Paris","Los Angeles"],"mode":"offset"}}],"agent":"off","needs_web":false}'),
        ("Previous turn: request: tell me about the okapi\nMessage: a picture?",
         '{"modules":[{"tool":"images","args":{"subject":"okapi"}}],"agent":"off","needs_web":false}'),
        ("Message: who is albert einstien", '{"modules":[{"tool":"lookup_entity","args":{"name":"Albert Einstein"}}],'
         '"agent":"off","needs_web":false}'),
        ("Message: whats a quokka", '{"modules":[{"tool":"lookup_entity","args":{"name":"Quokka"}}],'
         '"agent":"off","needs_web":false}'),
        ("Message: what is an SLA?", '{"modules":[],"agent":"off","needs_web":false}'),
        ("Message: draft an email to John to move the meeting",
         '{"modules":[{"tool":"office","args":{"kind":"email"}}],"agent":"off","needs_web":false}'),
        ("Message: make a deck about Ada Lovelace", '{"modules":[{"tool":"office","args":{"kind":"slides",'
         '"subject":"Ada Lovelace","research":"entity"}}],"agent":"auto","needs_web":true}'),
        ("Message: a deck about our Q3 numbers", '{"modules":[{"tool":"office","args":{"kind":"slides",'
         '"research":"none"}}],"agent":"auto","needs_web":false}'),
        ("Message: write a comparative study of the main project management tools on the market",
         '{"modules":[{"tool":"office","args":{"kind":"document"}}],"agent":"on","needs_web":true}'),
        ("Previous turn: a chart was shown | request: sales by quarter: Q1 120, Q2 150, Q3 170\nMessage: sort it "
         "highest first", '{"modules":[{"tool":"make_chart","args":{}}],"agent":"off","needs_web":false}'),
        ("Open deliverable: code \"Cargo bikes\" (index.html, style.css)\nMessage: ok put the report into the site",
         '{"modules":[],"agent":"off","needs_web":false,"canvas":"edit"}'),
        ("Open deliverable: deck \"Remote work\" (6 slides)\nMessage: can I get it as a pptx?",
         '{"modules":[],"agent":"off","needs_web":false,"canvas":"deliver"}'),
        ("Open deliverable: deck \"Remote work\" (6 slides)\nMessage: write a report about cargo bikes",
         '{"modules":[{"tool":"office","args":{"kind":"document","subject":"cargo bikes","research":"topic"}}],'
         '"agent":"auto","needs_web":true,"canvas":"new"}'),
        ("Previous turn: request: make a doc on Python\nOpen deliverable: document \"Python (snake)\" (5 "
         "sections)\nMessage: no, I meant the programming language", '{"modules":[{"tool":"office","args":{"kind":'
         '"document","subject":"Python programming language","query":"Python programming language history '
         'features","research":"topic"}}],"agent":"auto","needs_web":true,"canvas":"redo"}'),
    ),
}  # fmt: skip


def _hint_text(d: Decision | None, lang: str) -> str:
    if d is None or not d.modules:
        out = "aucun" if lang != "en" else "none"
    else:
        out = " ; ".join(f"{c.tool} {json.dumps(c.args, ensure_ascii=False, separators=(',', ':'))}" for c in d.modules)
    if d is not None and d.canvas:
        out += (" ; livrable : " if lang != "en" else " ; deliverable: ") + d.canvas
    return out


def previous_summary(history: list[dict] | None, lang: str = "fr") -> str:
    """The previous turn for the router: the server's memo context (« contexte : get_weather {…} »), a chart shown,
    and the start of the previous request. Never the model's own text."""
    from birds.harness import followup
    from birds.harness.agent import _CHART_MEMO

    if not history:
        return ""
    parts = []
    prev = followup.previous(history)
    if prev:
        parts.append(followup.memo_part(prev, lang))
    last = next((m for m in reversed(history) if m.get("role") == "assistant"), None) or {}
    if _CHART_MEMO.search(str(last.get("content") or "") + str(last.get("memo") or "")):
        parts.append("graphique affiché" if lang != "en" else "a chart was shown")
    if isinstance(last.get("drawing"), dict) or re.search(r"\bdraw_scene\b", str(last.get("memo") or "") +
                                                           str(last.get("content") or "")[-600:]):  # fmt: skip
        # a drawing shown (birds/harness/draw.py): « ajoute un soleil » is a change to it (draw_scene, edit)
        parts.append("dessin affiché (draw_scene)" if lang != "en" else "a drawing was shown (draw_scene)")
    if re.search(r"\bbird-image-[0-9a-f]{8}-v\d", str(last.get("memo") or "")):
        # a picture made by generate_image (the server's memo names its file): « plus réaliste » is a change to it
        parts.append("image générée affichée (generate_image, edit change pour la retoucher)" if lang != "en"
                     else "a generated picture was shown (generate_image, edit change to retouch it)")
    if isinstance(last.get("diagram"), dict):
        # a diagram shown (birds/harness/diagram.py): « ajoute une étape » is a change to it (make_diagram, edit)
        parts.append("schéma affiché (make_diagram)" if lang != "en" else "a diagram was shown (make_diagram)")
    from birds.harness import clarify

    asked = clarify.summary_part(history, lang)  # Bird asked a question last turn: this message is its answer
    if asked:
        parts.append(asked)
    ask = next((m for m in reversed(history) if m.get("role") == "user"), None)
    if ask and isinstance(ask.get("content"), str):
        parts.append(("demande : " if lang != "en" else "request: ") + " ".join(ask["content"].split())[:160])
    parts.append(subject_line(history, lang))
    return " | ".join(p for p in parts if p)


def messages(text: str, *, history=None, hints: Decision | None = None, lang: str = "fr", names=None,
             artifact: str = "") -> list[dict]:
    """[system, user]: the catalogue and the fixed examples (static: the endpoint reuses them from its prefix
    cache), then this turn. The examples sit in the system message, not as earlier turns, so a training record
    built from these messages (scripts/build_tools_mix.py) has a single assistant turn to learn."""
    from birds.harness import clarify

    lg = "en" if lang == "en" else "fr"
    shots = "\n".join(q.replace("\n", " / ") + " → " + a for q, a in (*_FEW_SHOT[lg], *clarify.EXAMPLES[lg]))
    head = "Examples:" if lg == "en" else "Exemples :"
    msgs = [{"role": "system", "content": catalog.text(lg, names) + "\n" + clarify.RULE[lg] + "\n" + head + "\n"
             + shots}]
    sep = ": " if lg == "en" else " : "
    turn = []
    prev = previous_summary(history, lg)
    if prev:
        turn.append(("Previous turn" if lg == "en" else "Tour précédent") + sep + prev)
    if artifact:  # a deliverable is open in the canvas: the router also says what the message does to it
        turn.append(catalog.CANVAS_LINE[lg].format(what=" ".join(artifact.split())[:240]))
    turn.append(("Hints" if lg == "en" else "Indices") + sep + _hint_text(hints, lg))
    msg = " ".join((text or "").split())[:MAX_MESSAGE_CHARS]
    turn.append("Message" + sep + msg)
    msgs.append({"role": "user", "content": "\n".join(turn)})
    return msgs


def build_prompt(tok, text: str, *, history=None, hints=None, lang="fr", names=None, structured: str = "",
                 artifact: str = "") -> str:  # fmt: skip
    from birds.render import prompt as render_prompt

    msgs = messages(text, history=history, hints=hints, lang=lang, names=names, artifact=artifact)
    p = render_prompt(tok, msgs, [], False)
    return p if structured else p + PREFIX


# ---------------------------------------------------------------- structured outputs: request shapes, detection

_PROBE_SCHEMA = {
    "type": "object",
    "properties": {"probe": {"type": "string", "enum": ["bird-router-ok"]}},
    "required": ["probe"],
    "additionalProperties": False,
}
_cache: dict[tuple, tuple[str, float]] = {}  # (url, model) -> (kind, monotonic time; 0 = for good)
_probes: dict[tuple, threading.Event] = {}
_probe_lock = threading.Lock()


def structured_extra(kind: str, schema: dict) -> dict:
    """Request fields that make the endpoint enforce ``schema`` on a /v1/completions call."""
    if kind == "structured_outputs":  # vLLM >= 0.10
        return {"structured_outputs": {"json": schema}}
    if kind == "guided_json":  # vLLM before 0.10 (removed later)
        return {"guided_json": schema}
    if kind == "response_format":  # OpenAI-style, accepted on completions by recent vLLM and SGLang
        return {"response_format": {"type": "json_schema", "json_schema": {"name": "bird_route", "schema": schema}}}
    if kind == "json_schema":  # llama.cpp server
        return {"json_schema": schema}
    return {}


def _key(llm) -> tuple:
    return (getattr(llm, "url", None) or id(llm), getattr(llm, "model", ""))


def probeable(llm) -> bool:
    """A remote OpenAI-compatible client we can ask (CompletionsClient), or a client that declares its support."""
    return hasattr(llm, "router_structured") or (hasattr(llm, "url") and hasattr(llm, "generate"))


def structured_kind(
    llm, *, deadline: float | None = None, kinds: tuple[str, ...] = STRUCTURED_KINDS, attempt_s: float = 4.0
) -> str:
    """The structured-output form this endpoint enforces, or ''. Detected once per (URL, model) and cached; a
    probe that could not reach the endpoint (paused, waking) is retried after ``FAIL_TTL_S``. ``kinds``: the forms to
    try, in order (a server known to be llama.cpp, which ignores the fields it does not know, starts with its own)."""
    if hasattr(llm, "router_structured"):
        return str(llm.router_structured or "")
    if not probeable(llm):
        return ""
    key = _key(llm)
    got = _cache.get(key)
    if got is not None and (got[1] == 0 or time.monotonic() - got[1] < FAIL_TTL_S):
        return got[0]
    end = deadline or time.monotonic() + PROBE_S
    with _probe_lock:
        got = _cache.get(key)
        if got is not None and (got[1] == 0 or time.monotonic() - got[1] < FAIL_TTL_S):
            return got[0]
        pending = _probes.get(key)
        if pending is None:
            _probes[key] = threading.Event()
    if pending is not None:
        # Concurrent first turns share one discovery. Leave time for the caller's own generation.
        if pending.wait(max(0, end - time.monotonic() - 1.2)):
            return _cache.get(key, ("", 0))[0]
        return ""
    try:
        # The hosted Fast profile uses llama.cpp. Check its native shape first, retaining
        # enforcement verification and every fallback if the deployment changes engines.
        if kinds is STRUCTURED_KINDS and getattr(getattr(llm, "model_spec", None), "key", "") == "bird-35b-fast":
            kinds = ("json_schema", *(k for k in kinds if k != "json_schema"))
        return _probe_forms(llm, key, kinds, end, attempt_s)
    finally:
        with _probe_lock:
            _probes.pop(key).set()


def _probe_forms(llm, key: tuple, kinds: tuple[str, ...], end: float, attempt_s: float) -> str:
    from birds.harness.llm import EndpointError

    reached = False
    complete = False
    for kind in kinds:
        if time.monotonic() > end - 1.2:
            break
        try:
            out = llm.generate(
                "Écris le mot bonjour.\n", PROBE_TOKENS, ["<|im_end|>"],
                deadline=min(end, time.monotonic() + attempt_s),
                extra={"temperature": 0, **structured_extra(kind, _PROBE_SCHEMA)},
            )  # fmt: skip
        except EndpointError as e:
            if e.kind in ("bad_request",):
                reached = True
                continue  # this server refuses the field: try the next form
            break  # unreachable, paused, waking, timeout: do not conclude
        except Exception:
            break
        reached = True
        try:
            if json.loads((out.get("text") or "").strip()) == {"probe": "bird-router-ok"}:
                _cache[key] = (kind, 0)
                log.info(json.dumps({"event": "router_structured", "kind": kind}))
                return kind
        except ValueError:
            pass
    else:
        complete = True
    # A short deadline may have prevented later formats from being tried.
    _cache[key] = ("", 0 if reached and complete else time.monotonic())
    return ""


def resolve_mode(cfg=None, llm=None, *, deadline: float | None = None) -> tuple[str, str]:
    """(mode, structured kind). ``BIRD_ROUTER`` / ``Config.router``: model | hybrid | regex | auto (default)."""
    want = str(getattr(cfg, "router", None) or os.environ.get("BIRD_ROUTER") or "auto").strip().lower()
    if want == "regex" or (cfg is not None and not getattr(cfg, "widgets", True)):
        return "regex", ""
    if want in ("model", "hybrid"):
        return want, structured_kind(llm, deadline=deadline) if llm is not None else ""
    if llm is None or not probeable(llm):
        return "regex", ""  # in-process or scripted client: nothing to ask, keep the parsers
    return "hybrid", structured_kind(llm, deadline=deadline)  # the live numbers: docs/HARNESS.md § 12


# ---------------------------------------------------------------- the decision


def _fallback(base: Decision, why: str, meta: dict) -> Decision:
    return Decision(list(base.modules), base.agent, base.needs_web, "fallback", {**meta, "fallback": why},
                    base.canvas)  # fmt: skip


# A task on text the user hands over (« résume ce mail : « … » », « analyse ce verbatim : … »): what the parsers
# read inside that text is content to work on, not a request.
_TEXT_TASK = re.compile(
    # a reply or a message to write from what the user hands over (« réponds à ce message : … », « écris un SMS à
    # ma femme : … »): the text after « : » is content to send, not a request
    r"\b(?:r[ée]ponds|r[ée]pondre|r[ée]pondez|reply|answer\s+(?:this|the)|"
    r"(?:[ée]cri[st]|[ée]crire|[ée]crivez|r[ée]dige[sz]?|r[ée]diger|envoie[sz]?|envoyer|pr[ée]pare[sz]?|write|draft|"
    r"send|compose)\s+(?:moi\s+|-moi\s+)?(?:un|une|le|la|ma|mon|a|an|the|my)\s+(?:petit\s+|court\s+|short\s+)?"
    r"(?:sms|textos?|messages?|mails?|e-mails?|courriels?|r[ée]ponses?|mots?|text|email|note)|"
    r"r[ée]sum\w*|synth[ée]tis\w*|corrig\w*|tradui\w*|reformul\w*|r[ée][ée]cri\w*|relis|relire|relecture|"
    r"analys\w*|am[ée]lior\w*|simplifi\w*|raccourci\w*|summari[sz]\w*|translat\w*|proofread\w*|rewrit\w*|"
    r"rephras\w*|correct\b|fix the (?:typos|grammar)|analy[sz]e|improve|shorten|simplify|tl;?dr|"
    # a deliverable made from what the user hands over (« fais une présentation à partir de ce texte : … »): the
    # text after « : » is the content, never an edit or a module request (audit 04/12/2026)
    r"(?:[àa]\s+partir|sur\s+la\s+base|en\s+t'appuyant\s+sur)\s+(?:de\s+|du\s+|des\s+)?(?:ce|cet|cette|ces|mon|ma|mes|"
    r"du|des|le|la|les)\s+(?:textes?|notes?|contenus?|mails?|e-mails?|courriels?|documents?|articles?|extraits?|"
    r"comptes?[- ]rendus?|brouillons?)|(?:from|based\s+on|using)\s+(?:this|these|my|the\s+following|the)\s+"
    r"(?:texts?|notes?|content|emails?|documents?|articles?|excerpts?|drafts?))\b",
    re.I,
)
_QUOTED = re.compile(r"«[^»]{12,}»?|“[^”]{12,}”?|\"[^\"]{12,}\"?|```.{12,}?(?:```|$)", re.S)


def _items(query: str) -> list[str]:
    return [fold(x).strip() for x in str(query or "").split(";") if x.strip()]


def _keep_list(d: Decision, base: Decision) -> None:
    """The parsers read a list of places (« a ; b ; c ») and the model's find_places covers fewer of them (one
    item as the query, another as ``near``): the list call is kept, never a single pin. ``meta['args_agree']``
    records whether the model's arguments matched the parsers' where both chose the same tool."""
    agree = True
    for i, c in enumerate(d.modules):
        b = base.get(c.tool)
        if b is None:
            continue
        agree = agree and fold(str(sorted(c.args.items()))) == fold(str(sorted(b.args.items())))
        if c.tool != "find_places" or ";" not in str(b.args.get("query", "")):
            continue
        listed = _items(b.args["query"])
        mine = _items(c.args.get("query", "")) + _items(c.args.get("near", ""))
        if len(_items(c.args.get("query", ""))) < len(listed) and all(
            any(m in x or x in m for x in listed) for m in mine
        ):
            d.modules[i] = Call(b.tool, dict(b.args))
            d.meta.setdefault("substituted", []).append("find_places list")
    d.meta["args_agree"] = agree


def own_words(text: str) -> str | None:
    """The user's instruction without the text they hand over, when the request is a task on pasted text
    (« résume ce mail : « … » »); None for any other request."""
    t = text or ""
    m = _QUOTED.search(t)
    head = t[: m.start()] if m else t.split(":", 1)[0] if ":" in t else ""
    rest = t[len(head) :]
    if not head or len(rest.strip()) < 12 or not _TEXT_TASK.search(head):
        return None
    # without the « : » that introduced the text: own_words(own_words(x)) is own_words(x) (intents.detect reads it)
    return " ".join((head.rstrip(" :") + " " + (_QUOTED.sub(" ", rest) if m else "")).split())


def _keep_file_job(d: Decision, base: Decision) -> None:
    """The job read against the files at hand (``file_job_base``) stands when the model names another job, or none.
    Measured live on 09/12/2026 (40 cases, the model not yet trained on file jobs): the module was chosen without a
    false start, but 10 jobs were wrong (« passe ce fichier Excel en CSV » → office_to_pdf, « passe ces photos en
    webp » → images_to_pdf). The parser knows the files; a job it cannot feed is never hinted. A net until the
    model is fine-tuned on the jobs, then to be measured again and removed if it no longer gains."""
    hint = base.get("file_job")
    if hint is None or not hint.args.get("job"):
        return
    mine = d.get("file_job")
    if mine is None:
        if len(d.modules) < catalog.MAX_MODULES:
            d.modules.insert(0, Call("file_job", dict(hint.args)))
            d.meta.setdefault("file_job_hint", "added")
        return
    if mine.args.get("job") != hint.args["job"]:
        mine.args.clear()
        mine.args.update(hint.args)
        d.meta.setdefault("file_job_hint", "job kept")


def merge(model: Decision, base: Decision, own: Decision | None = None) -> Decision:
    """hybrid: the model's decision, plus a confident parser call of a family the model left out (never a small
    « card » but the exact calculator: those are the model's choice). ``own`` is the
    parsers' decision on the user's own instruction (``own_words``) for a task on pasted text: a parser call that
    comes only from the pasted text is not added back over the model's choice."""
    mods = list(model.modules)
    fam = {catalog.BY_NAME[c.tool].family for c in mods}
    for c in base.modules:
        if catalog.BY_NAME[c.tool].kind == catalog.HINT or catalog.BY_NAME[c.tool].family in fam:
            continue
        if c.tool == "card" and c.args.get("kind") != "calc":
            # the small cards are the model's choice only: a parser guess (figures, matrix…) next to the chart or the
            # sheet the model chose is clutter. The exact calculator stays: its numbers come from code, not words.
            model.meta.setdefault("not_merged", []).append(f"card:{c.args.get('kind')}")
            continue
        if own is not None and own.get(c.tool) is None:
            model.meta.setdefault("not_merged", []).append(c.tool)
            continue
        mods.append(c)
    # the team: « auto » is the model leaving the choice to the harness, so a team the parsers read (« on ») holds;
    # the model's own « on » or « off » is kept (live 09/12/2026: 7 of the 24 hybrid errors were this « auto »)
    agent = "on" if model.agent == "auto" and base.agent == "on" else model.agent
    # needs_web stays the union (it opens the web tools), but the model's own word is kept apart: only it may
    # OWE a search (live 09/12/2026: « fais un graphique… 2021 » → the loose hint forced « recherche web » on a
    # chart of the user's own numbers, and the answer became « aucun sujet web n'a été fourni »)
    meta = dict(model.meta)
    meta["needs_web_model"] = bool(model.needs_web)
    return Decision(mods[: catalog.MAX_MODULES], agent, model.needs_web or base.needs_web, "hybrid",
                    meta, model.canvas or base.canvas, model.ask)  # fmt: skip


def owes_search(d: Decision) -> bool:
    """Whether this decision makes a web search a deliverable of the turn: the model's own ``needs_web`` when the
    decision is a hybrid one (the regex hint only opens the tools), the decision's otherwise."""
    return bool(d.meta.get("needs_web_model", d.needs_web)) if d.source == "hybrid" else bool(d.needs_web)


def own_decision(text: str, **kw) -> Decision | None:
    """The parsers' decision on the user's own instruction, for a task on pasted text; None otherwise."""
    own = own_words(text)
    return None if own is None else regex_decision(own, **kw)


def decide(
    llm,
    tok,
    text: str,
    *,
    history: list[dict] | None = None,
    attached: bool = False,
    lang: str = "fr",
    mode: str = "model",
    structured: str = "",
    budget: float = BUDGET_S,
    names: set[str] | None = None,
    cache_salt: str | None = None,
    base: Decision | None = None,
    artifact: str = "",
    canvas_hint: str = "",
    nets: bool = True,
) -> Decision:
    """One router call. Never raises: any failure gives the parsers' decision with ``source == "fallback"``.
    ``nets`` (``Config.parser_nets``, per model in birds/harness/models.py): the parsers' nets over the model's valid
    choice (a substituted call, the file job, the list of places). Off: the model's valid decision stands as it is;
    the veto against known false triggers (``validate``) applies either way.
    ``artifact``: the deliverable open in the canvas, described (``canvas.turn.describe``): the router then also
    answers ``canvas`` (edit | new | none); ``canvas_hint`` is the parsers' guess, its hint and its fallback."""
    from birds.harness.llm import EndpointError

    base = base or regex_decision(text, history=history, attached=attached, lang=lang)
    if artifact:
        base.canvas = canvas_hint if canvas_hint in catalog.CANVAS_CHOICES else "none"
    meta: dict = {"mode": mode, "structured": structured or "prompt", "hint_tools": base.tools()}
    if artifact:
        meta["canvas_hint"] = base.canvas
    if mode == "regex":
        return Decision(list(base.modules), base.agent, base.needs_web, "regex", meta, base.canvas)
    prompt = build_prompt(tok, text, history=history, hints=base, lang=lang, names=names, structured=structured,
                          artifact=artifact)  # fmt: skip
    schema = catalog.decision_schema(names, canvas=bool(artifact))
    extra = {"temperature": 0, **structured_extra(structured, schema)}
    if cache_salt:
        extra["cache_salt"] = cache_salt
    t0 = time.monotonic()
    try:
        out = llm.generate(prompt, MAX_TOKENS + (16 if artifact else 0), STOP, deadline=t0 + budget,
                           extra=extra)
    except EndpointError as e:
        return _fallback(base, e.kind, {**meta, "seconds": round(time.monotonic() - t0, 3)})
    except Exception as e:  # a client bug must not break the turn
        return _fallback(base, type(e).__name__, {**meta, "seconds": round(time.monotonic() - t0, 3)})
    seconds = round(time.monotonic() - t0, 3)
    meta["seconds"] = seconds
    meta["usage"] = {k: out.get(k) for k in ("prompt_tokens", "completion_tokens", "seconds", "busy_seconds",
                                               "cached_tokens", "finish_reason") if k in out}  # fmt: skip
    if seconds > budget * 1.5:
        return _fallback(base, "over_budget", meta)
    try:
        obj = parse_raw(out.get("text") or "", "" if structured else PREFIX)
    except ValueError:
        return _fallback(base, "invalid_json", {**meta, "invalid": True})
    context = previous_summary(history, lang)
    d, dropped, vetoed = validate(obj, text, context=context, names=names, attached=attached, lang=lang)
    # a module the model named with unusable arguments: the parser's call of the same tool, if it has one
    for tool, _why in dropped if nets else ():
        sub = base.get(tool)
        if sub is not None and d.get(tool) is None and len(d.modules) < catalog.MAX_MODULES:
            d.modules.append(Call(sub.tool, dict(sub.args)))
            meta.setdefault("substituted", []).append(tool)
    meta.update({"dropped": dropped, "vetoed": [t for t, _ in vetoed], "repaired": not structured})
    d.meta = meta
    if artifact and not d.canvas:
        # the model left it out (prompt mode): the parsers' guess, never « redo » (a rebuilt deliverable is the
        # model's decision only: the correction hint is a hint, review 2 of 04/12/2026)
        d.canvas = "none" if base.canvas == "redo" else base.canvas
        meta["canvas_fallback"] = True
    elif not artifact:
        d.canvas = ""
    if artifact and d.canvas == "redo" and {c.tool for c in d.modules} & _NOT_CONTENT:
        d.canvas = "none"  # « non, la météo à Lyon » is a module's request, never the deliverable rebuilt
        meta["canvas_veto"] = "a module's request"
    if artifact and d.canvas == "edit" and base.canvas != "edit":
        why = canvas_not_edit(d, base, text)
        if why:
            d.canvas = "none"
            meta["canvas_veto"] = why
    if nets and names is not None and "file_job" in names:
        _keep_file_job(d, base)
    if nets:
        _keep_list(d, base)
    if mode == "hybrid":
        d = merge(d, base, own_decision(text, history=history, attached=attached, lang=lang))
    if d.ask is not None:
        # the model asked; a known over-ask (the request names what was asked, a module has its arguments, Bird
        # asked just before, « fais au mieux »…) is dropped and the turn goes on as if none was asked
        from birds.harness import clarify

        why = clarify.overasked(text, d.ask, context=context, attached=attached, modules=d.modules, history=history)
        if not why and artifact and d.canvas == "edit":
            why = "an edit of the open deliverable"
        if why:
            d.meta["ask_dropped"] = why
            d.ask = None
    d.meta.update({"tools": d.tools(), "arg_keys": {c.tool: sorted(c.args) for c in d.modules}, "agent": d.agent,
                   "needs_web": d.needs_web, "source": d.source, "canvas": d.canvas})  # fmt: skip
    return d


_QUESTION = re.compile(
    r"^\W*(?:(?:and|et|so|alors|ok|okay)\s+)?(?:what|why|how|who|where|when|which|does|do|is|are|que|qu'est[- ]ce|pourquoi|comment|quel(?:le)?s?|"
    r"est[- ]ce\s+que|c'est\s+quoi|o[uù]|combien|explique[- ]moi|dis[- ]moi\s+(?:ce|pourquoi|comment))\b[^\n]*\?\s*$",
    re.I,
)
_EDIT_VERB = re.compile(
    r"\b(?:ajout\w*|rajout\w*|met[sz]?|mettre|change\w*|modifi\w*|remplace\w*|supprim\w*|enl[èe]v\w*|retir\w*|"
    r"corrig\w*|am[ée]lior\w*|d[ée]velopp\w*|ins[èe]r\w*|int[èe]gr\w*|parle\s+aussi|r[ée][ée]cri\w*|raccourci\w*|"
    r"allong\w*|traduis|add|put|change|replace|remove|delete|fix|improve|rewrite|shorten|expand|insert|mention|"
    r"include|update|edit|make\s+it|turn\s+it)\b",
    re.I,
)
# modules that answer on their own and never write into the open deliverable
_NOT_CONTENT = frozenset({"get_weather", "event", "clock", "find_places", "convert_currency", "find_company",
                          "route_travel", "get_brief", "about_bird", "work_calendar", "water_quality",
                          "energy_now", "find_demarche", "find_recipe", "air_quality", "natural_risks",
                          "energy_label", "find_medicine", "fuel_prices", "find_school", "station_traffic", "groundwater_level",
                          "file_job"})  # fmt: skip


def canvas_not_edit(d: Decision, base: Decision, text: str) -> str:
    """'' or why the router's « edit » of the open deliverable is a known false trigger (the parsers did not read
    an edit): a team task (research is the team's own deliverable), a request a module answers (« mets un rappel dans
    mon agenda lundi à 9h », « and what about the weather tomorrow? »), a question about the deliverable
    (« what does this chart show? ») or a task on pasted text (« améliore ce mail : Bonjour Paul… »). Live 02/12:
    11 of the 14 ``--canvas`` errors were « edit » on such requests."""
    if d.agent == "on":
        return "a team task"
    tools = {c.tool for c in [*d.modules, *base.modules]}
    if tools & _NOT_CONTENT:
        return "a module's request: " + ",".join(sorted(tools & _NOT_CONTENT))
    t = " ".join((text or "").split())
    if _QUESTION.match(t) and not _EDIT_VERB.search(t):
        return "a question about the deliverable"
    if own_words(t) is not None:
        return "a task on pasted text"
    return ""


def log_meta(d: Decision) -> dict:
    """Metadata only (tool names, argument NAMES, timings, reasons): never what the user wrote or an argument."""
    m = d.meta
    return {
        "mode": m.get("mode"),
        "source": d.source,
        "structured": m.get("structured"),
        "tools": d.tools(),
        "arg_keys": {c.tool: sorted(c.args) for c in d.modules},
        "hint_tools": m.get("hint_tools", []),
        "agent": d.agent,
        "needs_web": d.needs_web,
        "canvas": d.canvas or None,
        "canvas_hint": m.get("canvas_hint"),
        # the question asked, as metadata only (what was missing, how many options): never its words
        "ask": {"missing": d.ask.get("missing"), "options": len(d.ask.get("options") or [])} if d.ask else None,
        "ask_dropped": m.get("ask_dropped"),
        "seconds": m.get("seconds"),
        "fallback": m.get("fallback"),
        "dropped": [[t, w] for t, w in m.get("dropped", [])],
        "vetoed": m.get("vetoed", []),
        "substituted": m.get("substituted", []),
        # on the tools AND their arguments: « same tool » with one pin instead of a list of three is no agreement
        "agree": sorted(d.tools()) == sorted(m.get("hint_tools", [])) and m.get("args_agree", True),
    }


# ---------------------------------------------------------------- the hook Agent.run uses


_CLOCK_ASK = {
    "time": "quelle heure est-il à {}",
    "offset": "décalage horaire avec {}",
    "slot": "créneau commun entre {}",
}


def clock_text(call: Call) -> str:
    """Words ``clock.detect`` reads back into the same cities and mode."""
    cities, mode = call.args["cities"], call.args.get("mode") or ("slot" if len(call.args["cities"]) > 2 else "time")
    if mode == "slot" and len(cities) < 2:
        mode = "offset"
    joined = ", ".join(cities[:-1]) + " et " + cities[-1] if len(cities) > 1 else cities[0]
    return _CLOCK_ASK[mode].format(joined)


@dataclass
class Plan:
    """What the router decided for this turn, in the terms ``Agent.run`` uses. ``active`` False (router off, or it
    failed and the parsers took over): every method returns what the parsers would, so the turn is unchanged."""

    decision: Decision | None = None

    @property
    def active(self) -> bool:
        return self.decision is not None and self.decision.source in ("model", "hybrid")

    def found(self, found: list) -> list:
        """Replaces ``intents.detect`` (+ follow-up): the router's prefilled widget call, if any."""
        if not self.active:
            return found
        from birds.harness import intents

        d = self.decision
        # up to two prefilled calls (« météo à Lyon demain et les jours fériés de mai »): the harness makes both
        out = [intents.Intent(c.tool, dict(c.args), keep_web=d.needs_web) for c in d.modules
               if catalog.BY_NAME[c.tool].kind == catalog.PREFILL][: catalog.MAX_MODULES]  # fmt: skip
        # « une pharmacie autour de moi »: the catalogue has no form for « ask where the user is », so the parsers'
        # ask is kept unless the model grounded a place (a lookup without one was vetoed)
        asks = [i for i in found if i.mode == "ask" and not i.args]
        if asks and not any(i.tool == "find_places" and (i.args or {}).get("near") for i in out):
            return asks[:1] + [i for i in out if i.tool != asks[0].tool]
        return out

    def clock_words(self, words: str) -> str:
        if not self.active:
            return words
        c = self.decision.get("clock")
        return clock_text(c) if c else ""

    def allows(self, tool: str) -> bool:
        """event / images / make_chart: may the harness start it this turn?"""
        return not self.active or self.decision.get(tool) is not None

    def images(self, req: str, lang: str):
        from birds.harness import intents

        if not self.active:
            return intents.images(req, lang)
        c = self.decision.get("images")
        return intents.Intent("web_search", {"query": c.args["subject"]}, keep_web=True, mode="images") if c else None

    def routed(self, routed: set[str]) -> set[str]:
        """Tools withheld this turn: the chart offer follows the router; an office file with no need for the web
        loses the web tools (as ``agent.route``), and a need for the web keeps them."""
        if not self.active:
            return routed
        d, out = self.decision, set(routed)
        if d.get("make_chart"):
            out.discard("make_chart")
        else:
            out.add("make_chart")
        if d.needs_web:
            out -= {"web_search", "read_page"}
        elif d.get("office"):
            out |= {"web_search", "read_page"}
        return out

    def subject(self) -> tuple[str, str]:
        """(subject, research) of the deck or document the router chose (grounding.py), ('', 'none') otherwise."""
        c = self.decision.get("office") if self.active else None
        if c is None or not c.args.get("subject"):
            return "", "none"
        return str(c.args["subject"]), str(c.args.get("research") or "entity")

    def cards(self) -> list[str] | None:
        """The small modules' kinds the router decided (« card »), or None when it is off: the parsers decide."""
        if not self.active:
            return None
        return [c.args["kind"] for c in self.decision.modules if c.tool == "card" and c.args.get("kind")]

    def chart(self, chartable: bool) -> bool:
        return chartable if not self.active else self.decision.get("make_chart") is not None

    def ask(self) -> dict | None:
        """The clarifying question the model asked and the harness kept (clarify.py), or None."""
        return self.decision.ask if self.active and self.decision.ask else None


def plan_turn(agent, req: str, history, *, attached: bool, lang: str, deadline: float) -> Plan:
    """Called by ``Agent.run`` before the first generation. Never raises; logs metadata only."""
    cfg, llm = agent.cfg, agent.llm
    # the deliverable open in the canvas, set by the web app before it plans the turn (canvas_web.plan_for):
    # (description, the parsers' guess); the same call then serves the canvas, the team and the modules
    artifact, canvas_hint = getattr(agent, "_open_artifact", None) or ("", "")
    key = (req, len(history or []), bool(attached), lang, artifact)
    memo = getattr(agent, "_router_memo", None)
    if memo is not None and memo[0] == key:  # asked already in this request (Albatros: is it a team task?)
        return memo[1]
    from birds.harness import turnchecks

    if not artifact and not attached and turnchecks.small_talk(req, history):
        # « Bonjour, ça va ? », « merci ! »: nothing to route, and the call cost about 0.9 s (up to 1.8 s) before the
        # first token (harness pass 02/12/2026); the parsers stay on, as when the router is off
        log.info(json.dumps({"event": "router_skip", "why": "small_talk"}))
        return Plan(None)
    try:
        left = deadline - time.monotonic() - 5.0
        if left < 1.5:
            return Plan(None)  # no time for a router call: the parsers decide
        mode, kind = resolve_mode(cfg, llm, deadline=time.monotonic() + min(PROBE_S, max(0.0, left)))
        if mode == "regex":
            return Plan(None)
        budget = float(os.environ.get("BIRD_ROUTER_BUDGET_S") or getattr(cfg, "router_budget_s", None) or BUDGET_S)
        names = available_names(cfg, agent)
        d = decide(llm, agent.tok, req, history=history, attached=attached, lang=lang, mode=mode, structured=kind,
                   budget=max(1.5, min(budget, left)), names=names, cache_salt=cfg.cache_salt, artifact=artifact,
                   canvas_hint=canvas_hint, base=file_job_base(agent, req, history, attached, lang, names),
                   nets=bool(getattr(cfg, "parser_nets", True)))  # fmt: skip
    except Exception as e:  # routing must never break a turn
        log.warning(json.dumps({"event": "router_error", "error": type(e).__name__}))
        return Plan(None)
    meta = log_meta(d)
    log.info(json.dumps({"event": "router", **meta}, ensure_ascii=False))
    try:
        agent.audit.log("router", **meta)
    except Exception:
        pass
    plan = Plan(d)
    try:
        if transient_fallback(d):
            # a fallback because the endpoint was not up (waking, down, unreachable) is not kept as the turn's plan:
            # the next call of the same turn asks the model again (code review 10/12/2026: a router that met a
            # waking endpoint planned the whole turn by the rules, after the model was up). It is kept aside, and
            # becomes the turn's plan once the canvas branch is chosen on it (``keep_transient``): the canvas turn
            # never asks again and decides differently from the plan it was chosen on
            agent._router_transient = (key, plan)
        else:
            agent._router_memo = (key, plan)
    except Exception:  # an agent that takes no attribute: asked again
        pass
    return plan


def _free_code(cfg, agent=None) -> bool:
    """The model writes its pages its own way (models.ModelSpec.free_code: Bird 35B): the look at a site is for it;
    Bird S 4B's catalogue stays byte for byte the same."""
    if getattr(cfg, "free_code", False):
        return True
    from birds.harness import models

    spec = models.spec_of(getattr(agent, "llm", None)) if agent is not None else None
    return bool(spec is not None and spec.free_code)


# only an endpoint that was not up: a slow answer (timeout) or a server error is the model's state for this turn too,
# and asking again would double the wait (code review 10/12/2026)
TRANSIENT_FALLBACKS = frozenset({"waking", "endpoint_down", "unreachable"})


def keep_transient(agent) -> None:
    """The canvas branch was chosen on this turn's plan: a plan kept aside (a transient fallback) becomes the turn's
    plan, so the derived canvas agent reuses it (turn.derive_agent)."""
    held = getattr(agent, "_router_transient", None)
    if held is not None and getattr(agent, "_router_memo", None) is None:
        try:
            agent._router_memo = held
        except Exception:  # noqa: BLE001
            pass


def transient_fallback(d) -> bool:
    """The decision is the parsers' because the endpoint was not up (waking, down, unreachable), not a bad answer."""
    return getattr(d, "source", "") == "fallback" and (getattr(d, "meta", None) or {}).get("fallback") in \
        TRANSIENT_FALLBACKS  # fmt: skip


def available_names(cfg, agent=None) -> set[str]:
    """The catalogue for this deployment: modules whose tool is allowed (and data analysis when run_python is)."""
    names = {m.name for m in catalog.MODULES if m.available}
    allowed = agent._allowed() if agent is not None else set(getattr(cfg, "allowed_tools", ()))
    from birds.opendata_schemas import OPENDATA_NAMES

    for tool in ("get_weather", "find_places", "find_company", "convert_currency", "make_chart", *OPENDATA_NAMES):
        if tool not in allowed:
            names.discard(tool)
    if "web_search" not in allowed:
        names.discard("images")
        names.discard("find_recipe")  # recipes come from Bird's web search and the pages it opens
    if "find_demarche" in names:
        from birds.harness import demarches_index

        if not demarches_index.ready():
            names.discard("find_demarche")  # « Vos droits et démarches »: offered only once the DILA index is imported
    if "find_medicine" in names:
        from birds.harness import medicines_index

        if not medicines_index.ready():
            names.discard("find_medicine")  # offered only once the medicines database is imported
    if python_on(cfg):
        names.add("data_analysis")
        names.add("run_code")  # run → observe → fix on Bird's computer (birds/harness/pyfix.py): a hint
    if agent is not None and getattr(agent, "_recall", None) is not None:
        names |= set(catalog.RECALL_MODULES)  # the person's own recall, bound for this turn (recall_intents.py)
    if agent is not None and getattr(agent, "_knowledge", None) is not None:
        names |= set(catalog.KNOWLEDGE_MODULES)  # the person's knowledge bases, bound for this turn
    if agent is not None and getattr(agent, "_job_names", None) and "file_job" in allowed:
        names.add("file_job")  # Bird Runner is configured and the conversation holds a file (Agent._allowed)
    if "look_at_site" in allowed and _free_code(cfg, agent):
        names.add("look_at_site")  # « inspire-toi de ce site »: a model that writes its pages freely (Bird 35B)
    if agent is not None and "run_command" in allowed:
        names.add("console")  # Bird Runner is configured: the console may be chosen for this turn (a hint)
    if "generate_image" in allowed and getattr(cfg, "widgets", True):
        from birds.harness import imagegen

        if imagegen.configured():  # an image endpoint with its key (docs/IMAGES.md); else the catalogue is unchanged
            names.add("generate_image")
    return names


def file_job_base(agent, text: str, history, attached: bool, lang: str, names: set[str]) -> Decision | None:
    """The parsers' decision with the file-job hint in front, on a turn that offers ``file_job``; None otherwise
    (``decide`` then computes the ordinary one). The hint reads the names of the files at hand: a job they cannot
    feed is never hinted (intents.file_job)."""
    if "file_job" not in names:
        return None
    from birds.harness import intents

    tiers = getattr(agent, "_job_tiers", None) or [getattr(agent, "_job_names", None) or []]
    hit = intents.file_job_hint(text, lang, tiers)
    if hit is None or not hit.args:
        return None
    base = regex_decision(text, history=history, attached=attached, lang=lang)
    base.modules = [Call("file_job", dict(hit.args)), *(c for c in base.modules if c.tool != "office")][: catalog.MAX_MODULES]
    return base


# ---------------------------------------------------------------- the conversation's subject (owner report 04/12/2026)
# « fais pour tous les episodes » after a sourced answer on the Star Academy 2026 audiences: the router saw only
# « demande : Je peux préparer un tableau … » (Bird's own offer, pasted back) and said needs_web false. The subject the
# conversation searched now reaches it, built by the SERVER (the user's request that named it, the memo's queries and
# source sites), never from the model's prose.

_ROWS = (("episode", re.compile(r"\b(?:[ée]pisodes?|primes?|[ée]missions?|saisons?|shows?)\b", re.I)),
         ("date", re.compile(r"\b(?:semaines?|mois|jours?|journ[ée]es?|dates?|ann[ée]es?|weeks?|months?|days?|"
                             r"matchdays?|years?|20\d\d)\b", re.I)))  # fmt: skip
_ASK_HEAD = re.compile(r"^\W*(?:(?:quelles?|quels?)\s+(?:sont|ont\s+[ée]t[ée]|pour)\s+|what\s+(?:are|were)\s+|"
                       r"donne[- ]moi\s+|cherche\s+|(?:et\s+)?(?:les|la|le)\s+(?=\w))", re.I)  # fmt: skip
_BAD = re.compile(r"[\[\]{}<>|\\\n\r\t\"]")


def subject_line(history: list[dict] | None, lang: str = "fr") -> str:
    """« sujet de la conversation : … ; recherches : « … » ; sources : … », only when the conversation searched the
    web (turnchecks.searched_before); at most 240 characters."""
    from birds.harness import turnchecks

    if not history or not turnchecks.searched_before(history):
        return ""
    subject = turnchecks.conversation_subject(history, lang)
    memo = turnchecks.web_memo(history, lang)
    if not (subject or memo):
        return ""
    head = "sujet de la conversation : " if lang != "en" else "conversation subject: "
    line = head + " ; ".join(p for p in (subject[:120], memo) if p)
    return line if len(line) <= 240 else line[:239].rsplit(" ", 1)[0] + "…"


def compile_subject(history: list[dict] | None, lang: str = "fr") -> str:
    """The conversation's subject as a compile_table argument: the server's subject (turnchecks.conversation_subject)
    without its question words, at most catalog.MAX_STR characters, cut at a word."""
    from birds.harness import turnchecks

    subject = " ".join(_BAD.sub(" ", turnchecks.conversation_subject(history, lang)).split())
    for _ in range(2):  # « Quelles sont les audiences … » → « audiences … »
        subject = _ASK_HEAD.sub("", subject).strip(" ?!.:;,")
    if len(subject) > catalog.MAX_STR:
        subject = subject[: catalog.MAX_STR].rsplit(" ", 1)[0]
    return subject


def compile_call(text: str, history: list[dict] | None, lang: str = "fr") -> Call | None:
    """The parsers' compile_table hint: a set of rows asked right after a turn that searched (turnchecks.compile_ask),
    on the conversation's subject. None when no subject reads back (the model decides alone)."""
    from birds.harness import turnchecks

    if not turnchecks.compile_ask(text, history):
        return None
    subject = compile_subject(history, lang)
    if not subject:
        return None
    rows = next((k for k, rx in _ROWS if rx.search(text)), None) or next(
        (k for k, rx in _ROWS if rx.search(subject)), "item")
    args, _why = catalog.check_args("compile_table", {"subject": subject, "rows": rows})
    return Call("compile_table", args) if args else None


# the router's examples of a compiled table, appended here (the lists above stay as they are)
_FEW_SHOT = {
    "fr": (*_FEW_SHOT["fr"],
           ("Tour précédent : demande : Quelles audiences pour la Star Academy 2026 ? | sujet de la conversation : "
            "Quelles audiences pour la Star Academy 2026 ? ; recherches : « audiences Star Academy 2026 » ; sources : "
            "puremedias.com\nMessage : fais pour tous les episodes",
            '{"modules":[{"tool":"compile_table","args":{"subject":"audiences Star Academy 2026","rows":"episode"}}],'
            '"agent":"on","needs_web":true}'),
           ("Tour précédent : demande : voici mes ventes : janvier 120, février 135\nMessage : fais pour toutes les "
            "lignes", '{"modules":[],"agent":"auto","needs_web":false}')),
    "en": (*_FEW_SHOT["en"],
           ("Previous turn: request: diesel price in France in January 2025? | conversation subject: diesel price in "
            "France in January 2025 ; searches: « diesel price France January 2025 »\nMessage: do it for every "
            "month", '{"modules":[{"tool":"compile_table","args":{"subject":"diesel price in France 2025","rows":'
            '"date"}}],"agent":"on","needs_web":true}'),),
}  # fmt: skip
