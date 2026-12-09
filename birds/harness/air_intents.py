"""Hints for air_quality (birds/harness/tools/opendata/air.py): the air and the pollens at a place, now and over the
coming days, asked in the user's own words. The model decides (catalogue entry ``air_quality``); this parser only
prefills the clear asks (« qualité de l'air à Lyon », « pollens à Nantes cette semaine », "air quality in Paris
today") and names the known look-alikes:

- the air indoors (an office, a flat, a car, a purifier, air conditioning), an airline, a laptop, a draught;
- other pollutions (water, soil, noise, light), bee pollen, a plant's pollination;
- health and treatment (« que prendre contre l'allergie au pollen ? »): never a card, never medical advice;
- history, rankings and statistics (« ville la plus polluée », « depuis 2010 »), a sensor to buy;
- writing, code, lessons and definitions (« c'est quoi les PM2,5 ? », « rédige un article sur la pollution »).

A place is needed (a town in the words): without one the model may still ask. Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import FIRST_NAMES, Intent, known_place
from birds.harness.water_intents import _NAME

# the outdoor air or the pollens themselves
CUE = re.compile(
    r"\bqualit[ée]\s+de\s+l'air\b|\bpollution\s+(?:de\s+l'air|atmosph[ée]rique|aux\s+particules)\b|"
    r"\bpics?\s+de\s+pollution\b|\b[ée]pisodes?\s+de\s+pollution\b|\bindice\s+(?:atmo|de\s+pollution|aqi)\b|"
    r"\bl'air\b[^.?!]{0,30}\b(?:pollu[ée]|respirable|sain|bon|mauvais|pur|propre)\b|"
    r"\bparticules\s+fines\b|\bpm\s?(?:2[.,]5|10)\b|\b(?:taux|niveau|concentration)s?\s+d'ozone\b|"
    r"\bpollens?\b|"
    r"\bair\s+(?:quality|pollution)\b|\baqi\b|\bsmog\b|\bfine\s+particles\b|\bozone\s+levels?\b|"
    r"\bhow\s+(?:clean|polluted)\s+is\s+the\s+air\b|\bis\s+the\s+air\b[^.?!]{0,20}\b(?:clean|polluted|safe|bad|good)\b",
    re.I,
)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(r"\bair\b|l'air|pollu|pollen|particule|\bpm\s?(?:2|10)|ozone|\baqi\b|smog|atmo|respir|allerg|"
                   r"gramin|bouleau|ambroisie|birch|ragweed|hay\s+fever|rhume\s+des\s+foins|dioxyde|\bno2\b", re.I)  # fmt: skip
# not the outdoor air of a place
NOT = re.compile(
    r"\b(?:int[ée]rieure?|indoor|bureaux?|open\s+space|maison|appartement|chambre|logement|salle|classe|[ée]cole|"
    r"habitacle|voiture|m[ée]tro|avion|cabine|purificateur|purifier|climatis\w*|ventilation|vmc|filtres?|capteurs?|"
    r"sensor|d[ée]tecteur|air\s+france|air\s+(?:conditionn[ée]|comprim[ée]|fryer|max|force|jordan)|macbook|ipad|"
    r"courants?\s+d'air|"
    r"pollution\s+(?:de\s+l'eau|des\s+(?:sols|eaux|oc[ée]ans|mers|plages)|sonore|lumineuse|plastique|num[ée]rique|"
    r"visuelle)|sols?\s+pollu[ée]s?|noise|light\s+pollution|"
    r"pollen\s+(?:d'abeilles?|de\s+fleurs|frais|bio)|bee\s+pollen|pollinis\w*|pollinat\w*|compl[ée]ment\s+alimentaire|"
    r"m[ée]dicaments?|traitements?|antihistaminiques?|rem[èe]des?|soigner|gu[ée]rir|que\s+prendre|d[ée]sensibilis\w*|"
    r"sympt[ôo]mes?|medication|medicine|treatment|remed(?:y|ies)|cure|symptoms?|"
    r"plus\s+pollu[ée]e?s?|most\s+polluted|classement|ranking|historique|[ée]volution|statistiques?|"
    r"depuis\s+(?:19|20)\d\d|en\s+(?:19|20)\d\d|in\s+(?:19|20)\d\d|since\s+(?:19|20)\d\d|l'ann[ée]e\s+derni[èe]re|"
    r"last\s+year|morts?|d[ée]c[èe]s|deaths?|"
    r"zfe|crit'?air|vignette|amende|circulation\s+altern[ée]e|prix|tarif|co[uû]t)\b",
    re.I,
)
# writing, code, a lesson or a definition: the air is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]|dissertation|mail|e-mail|courriel|lettre|post|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|slogan|affiche)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:est\s+calcul\w*|calcule|fonctionne|marche|se\s+forme|r[ée]duire|lutter|se\s+prot[ée]ger|mesure)|"
    r"pourquoi|explique\w*|c'est\s+quoi|qu'est-ce\s+qu|d[ée]finition|d[ée]finis|"
    r"how\s+(?:does|is|do|to)|why|explain|what\s+is|what's|what\s+are|what\s+does)\b",
    re.I,
)
_FIGURE = re.compile(r"\bwhat(?:'s|\s+is)\s+the\s+(?:aqi|air\s+quality|pollen)\b", re.I)
# the place, after « à / de / in / at / for … »: a capitalised name or a known place (matches may overlap)
_PLACE = re.compile(
    rf"(?=\b(?:[àa]|au|aux|de|du|d'|en|in|at|for|of|dans|sur|pour|near|around|vers)\s+(?:la\s+(?:ville|commune)\s+"
    rf"(?:de\s+|d'))?(?P<x>{_NAME}))"
)
# « qualité de l'air Lyon », « pollens Nantes », « air quality Berlin »: the name right after the words, at the end
_TAIL = re.compile(r"\b(?:l'air|pollens?|pollution|quality|aqi)\s+(?P<x>[A-ZÀ-Ý][\w'À-ÿ-]*(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]*)*)\s*$")
# « Lyon : qualité de l'air ? », « Grenoble, pollens en ce moment ? »: the name first
_HEAD = re.compile(r"^(?P<x>[A-ZÀ-Ý][\w'À-ÿ-]*(?:[ -][A-ZÀ-Ý][\w'À-ÿ-]*)*)\s*[:,]\s")
_HEAD_STOP = {"l'air", "air", "qualité", "qualite", "pollen", "pollens", "pollution", "the", "quality", "chez", "moi",
              "nous", "ma", "mon", "votre", "notre", "ville", "commune", "my", "our", "your", "ce", "cette", "this",
              "particules", "ozone", "bouleau", "graminées", "graminees", "ambroisie", "aulne", "armoise", "olivier",
              "moment", "semaine", "matin", "soir", "jour", "today", "tomorrow", "demain", "now", "europe", "france",
              "ile", "île", "extérieur", "exterieur"}  # fmt: skip
_STOP = _HEAD_STOP | {"la", "le", "les"}
_TRAIL = re.compile(r"\s+(?:est|is|ok|svp|stp|please|aujourd'hui|today|tomorrow|demain|maintenant|now|ce|cette|this|"
                    r"right|en)$", re.I)  # fmt: skip


def place_in(text: str) -> str:
    """The place these words name (the last one written), or ''."""
    t = re.sub(r"[?!.]+\s*$", "", " ".join(str(text or "").replace("’", "'").split()))
    best = ""
    for m in [*_HEAD.finditer(t), *_PLACE.finditer(t), *_TAIL.finditer(t)]:
        x = m.group("x").strip(" '-")
        while _TRAIL.search(x):
            x = _TRAIL.sub("", x)
        head = x.split()[0].lower() if x.split() else ""
        if len(x) < 2 or head in _HEAD_STOP or x.lower() in _STOP or x.lower() in FIRST_NAMES:
            continue
        if not (x[:1].isupper() or known_place(x)):
            continue
        best = x
    return best


def air(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 200 or not CUE.search(t) or NOT.search(t) or WRITING.search(t):
        return None
    # « what's the AQI in London? » asks the figure; « what is the AQI? », « why is the air polluted… » a lesson
    if HOWTO.search(t) and not _FIGURE.search(t):
        return None
    x = place_in(t)
    if not x:
        return None
    return Intent("air_quality", {"place": x}, keep_web=False, mode="air")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks an air_quality call the model proposed."""
    t = text or ""
    if not VOCAB.search(t):
        return "air: none of the family's words"
    if NOT.search(t):
        return "air false trigger (indoor air, another pollution, a treatment, history or a ranking)"
    if WRITING.search(t):
        return "air false trigger (writing, code or a lesson)"
    if HOWTO.search(t) and not place_in(t):
        return "air false trigger (a definition or a how-to with no place)"
    return ""
