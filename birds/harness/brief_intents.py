"""Hints for get_brief (birds/harness/tools/opendata/brief.py): « Fais-moi mon brief du matin », « brief du jour à
Nantes », "morning brief". The model decides (catalogue entry ``get_brief``); this parser only prefills the clear
asks and names the known look-alikes: a brief to WRITE (« rédige le brief créatif pour l'agence »), a debrief, a
brief ON a topic (« fais-moi un brief sur le dossier Dupont »), a team briefing to prepare.

Arguments: ``day`` (today, or tomorrow when the words say so: « mon brief pour demain »; always set, so the call is
prefilled even with no town), the town only when the user wrote one (« à Lyon », "in Lyon"), never guessed;
``markets`` when the words ask for the markets or leave them out."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

# the ask itself: a brief / briefing / point / récap of the morning or the day, or "my brief"
ASK = re.compile(
    r"\bbrief(?:ing)?s?\s+(?:du\s+|de\s+(?:la\s+)?|of\s+the\s+)?(?:demain|matin|jour|journ[ée]e|quotidien|matinal|day|"
    r"morning|daily)\b|"
    r"\b(?:morning|daily|matinal|quotidien)\s+brief(?:ing)?\b|"
    r"\b(?:mon|ma|my|le|the|un|a)\s+brief(?:ing)?\b(?=\s*(?:$|[?!.]|s'il|stp|svp|please|pour\s+(?:aujourd'hui|ce\s+matin|"
    r"today)|today|(?:à|a|pour|in|for)\s+[A-ZÀ-Ýa-zà-ÿ]|(?:du|de|of)\s+(?:matin|jour|day|morning)|avec|with|sans|without))|"
    r"\bbrief\s+me\b(?=\s*(?:$|[?!.]|on\s+(?:my|the)\s+day|for\s+today|this\s+morning|please))|"
    r"\b(?:le\s+)?point\s+du\s+(?:matin|jour)\b|\br[ée]cap\s+du\s+(?:matin|jour)\b|"
    r"\bwhat\s+do\s+i\s+need\s+to\s+know\s+(?:today|this\s+morning)\b|"
    r"\bqu'?est[- ]ce\s+que\s+je\s+dois\s+savoir\s+(?:ce\s+matin|aujourd'hui)\b",
    re.I,
)
# writing, preparing or debriefing: the brief is a document to produce, or a summary of a topic
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|pr[ée]par\w*|templates?|mod[èe]les?\s+de|exemples?\s+de|trame|draft\w*|"
    r"write|writing|create|cr[ée]e[rz]?|structure\w*|comment\s+(?:faire|r[ée]diger|[ée]crire)|how\s+to|"
    r"mail|e-mail|courriel|slides?|pr[ée]sentation|document)\b|"
    r"\bbrief(?:ing)?s?\s+(?:cr[ée]atif|client|cr[ée]ative|design|marketing|projet|project|produit|product|"
    r"commercial|graphique|d'?agence|de\s+(?:projet|campagne|mission|production|l'agence|tournage)|pour\s+(?:l'|le|la|"
    r"mon|ma|mes|notre|nos|un|une|the|my|our)\s*(?:agence|client|[ée]quipe|graphiste|designer|freelance|prestataire|"
    r"team|agency|r[ée]union|meeting|projet|project|campagne))|"
    r"\bbrief(?:ing)?\s+(?:me\s+)?(?:sur|on|about|au\s+sujet)\s+(?!(?:my|the|ma|la)\s+(?:day|journ[ée]e))|"
    r"\bd[ée]-?brief\w*|\bbriefer\b|\bbriefe[rz]?\s+(?:l'|les|mon|mes|ton|son|the)",
    re.I,
)
# words of a day ask the model may read as the brief (« quoi de neuf ce matin », "what's my day looking like"); with
# none of them the brief is a false trigger (« quelle météo demain » is the weather's)
DAY_WORDS = re.compile(r"\b(?:brief\w*|topo|r[ée]cap\w*|matin|morning|jour|journ[ée]e|aujourd'hui|today|day|"
                       r"catch\s+me\s+up)\b", re.I)  # fmt: skip
TOMORROW = re.compile(r"\b(?:demain|tomorrow)\b", re.I)
MARKETS_YES = re.compile(r"\b(?:avec|with|et|and|plus|\+)\s+(?:la\s+|les\s+|the\s+)?(?:bourse|march[ée]s|markets?|"
                         r"stocks?|cac\s*40|cours)\b", re.I)  # fmt: skip
MARKETS_NO = re.compile(r"\b(?:sans|without|no)\s+(?:la\s+|les\s+|the\s+)?(?:bourse|march[ée]s|markets?|stocks?)\b",
                        re.I)  # fmt: skip
# « … à Lyon », « … pour Saint-Étienne », "… in Lyon", "… for Bordeaux": the town the user named
_PLACE = re.compile(
    r"\b(?:à|a|pour|sur|in|for|at)\s+(?P<p>(?:[Ll]e\s+|[Ll]a\s+|[Ll]es\s+|[Ll]')?[A-ZÀ-Ýa-zà-ÿ][\wÀ-ÿ'’-]*"
    r"(?:[ -](?:sur|sous|en|de|du|la|le|les|lès|d'[\wÀ-ÿ-]+|[A-ZÀ-Ý][\wÀ-ÿ'’-]*)){0,4})"
)
_NOT_PLACE = re.compile(
    r"^(?:moi|me|nous|l'?[ée]quipe|aujourd'hui|today|demain|tomorrow|ce|cette|la|le|les|un|une|mon|ma|mes|my|the|"
    r"matin|morning|jour|day|journ[ée]e|bourse|march[ée]s?|markets?|stocks?|cac|cours|actu\w*|news|m[ée]t[ée]o|weather|"
    r"vous|toi|you|me|us|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday|ici|here|chez|maison|home|work|travail|bureau)$",
    re.I,
)  # fmt: skip


def _place(text: str) -> str:
    from birds.harness.intents import known_place

    for m in _PLACE.finditer(text):
        p = re.split(r"\s+(?:avec|with|et|and|sans|without|stp|svp|please|ce|this|aujourd'hui|today|demain|tomorrow)\b",
                     m.group("p"), maxsplit=1, flags=re.I)[0].strip(" ,'’-")  # fmt: skip
        first = p.split()[0] if p else ""
        if not p or _NOT_PLACE.match(first) or _NOT_PLACE.match(p):
            continue
        if p[:1].isupper() or known_place(p) or known_place(first):
            return p[:80]
    return ""


def brief(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 200 or not ASK.search(t) or WRITING.search(t):
        return None
    args: dict = {"day": "tomorrow" if TOMORROW.search(t) else "today"}
    place = _place(t)
    if place:
        args["place"] = place
    if MARKETS_NO.search(t):
        args["markets"] = "no"
    elif MARKETS_YES.search(t):
        args["markets"] = "yes"
    # no town in the words: the browser's « Ma ville », or the card asks (never a guess, never an IP lookup)
    return Intent("get_brief", args, keep_web=False, mode="brief")


def asked(text: str) -> bool:
    """The words ask for the day's brief (hint and fallback of the router; the bench's « started »)."""
    t = " ".join(str(text or "").replace("’", "'").split())
    return bool(t) and len(t) <= 200 and bool(ASK.search(t)) and not WRITING.search(t)


# the day's news, not the user's brief (« quelles sont les actualités du jour ? », « revue de presse du matin »,
# "news about Airbus today"): a news search answers with the headlines and their sources; the brief is the
# person's own morning (weather, agenda, markets) and is started only by its own words (live 02/12: 3 such calls)
NEWS = re.compile(r"\b(?:actu(?:alit[ée]s?|s)?|infos?|informations|nouvelles|news|headlines|titres|revue\s+de\s+presse|"
                  r"press\s+review|une\s+des\s+journaux|journal)\b", re.I)  # fmt: skip
# the brief's other parts: with one of them next to the news, the words ask for the day (« météo, actus, agenda »)
PARTS = re.compile(r"\b(?:m[ée]t[ée]o|weather|agenda|calend\w*|rendez-vous|meetings?|bourse|march[ée]s|markets?|"
                   r"ma\s+journ[ée]e|my\s+day|la\s+journ[ée]e\s+qui|start\s+my\s+day)\b", re.I)  # fmt: skip


def veto(text: str) -> str:
    """'' or why a get_brief the model chose is a known false trigger: a brief to write, a debrief, a brief on a
    topic, the day's news asked without the brief's own words, or no ask for the day at all (« quelle météo demain »
    is the weather's)."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if WRITING.search(t):
        return "brief false trigger (a brief to write, a debrief or a topic)"
    if NEWS.search(t) and not ASK.search(t) and not PARTS.search(t):
        return "brief false trigger (the news: a news search, not the brief)"
    if not (ASK.search(t) or DAY_WORDS.search(t)):
        return "brief false trigger (no ask for the day)"
    return ""


def ground(args: dict, src: str) -> str:
    from birds.harness.router import grounded

    p = str(args.get("place") or "")
    if p and not grounded(p, src):
        return "place not in the user's words"
    return ""
