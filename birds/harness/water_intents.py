"""Hints for water_quality (birds/harness/tools/opendata/water.py): the tap water of a French commune, asked in the
user's own words. The model decides; this parser only prefills the clear asks (« l'eau du robinet est-elle potable à
Lille ? », « nitrates dans l'eau de Quimper », « tap water quality in Lyon ») and names the known look-alikes:
bathing or sea water, bottled water, a bill or a price, a well of one's own, a fountain to find on the map, the air,
a piece of writing or a how-to with no commune. Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import FIRST_NAMES, Intent, known_place

# the tap water itself: « eau du robinet », « eau potable », « qualité de l'eau », « l'eau est-elle potable »,
# « nitrates / calcaire / chlore … dans l'eau », « tap water », « drinking water », « water quality »
CUE = re.compile(
    r"\beau\s+(?:du\s+robinet|potable|de\s+(?:distribution|consommation|ville)|courante)\b|"
    r"\bqualit[ée]\s+de\s+l'eau\b|\banalyses?\s+de\s+l'eau\b|"
    r"\bl'eau\b[^.?!]{0,40}\b(?:potable|buvable|bonne\s+[àa]\s+boire|calcaire|dure|chlor[ée]e|pollu[ée]e|contamin[ée]e|"
    r"conforme|nitrat\w*|pesticides?|bact[ée]ri\w*|chlore|plomb)\b|"
    r"\b(?:nitrat\w*|pesticides?|calcaire|duret[ée]|chlore|bact[ée]ri\w*|e\.?\s*coli|pfas)\b[^.?!]{0,30}\bl'eau\b|"
    r"\bboire\s+l'eau\b|"
    r"\btap\s+water\b|\bdrinking\s+water\b|\bwater\s+quality\b|\bwater\b[^.?!]{0,30}\b(?:safe\s+to\s+drink|drinkable|"
    r"potable|nitrates?|hard(?:ness)?)\b",
    re.I,
)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it (« soucis de
# nitrates dans le réseau d'eau », « contrôle sanitaire de l'ARS » are the model's to read, not the parser's)
VOCAB = re.compile(r"\beaux?\b|d'eau|l'eau|\bwater\b|robinet|potab|buvable|nitrat|pesticid|calcaire|duret[ée]|"
                   r"chlor|bact[ée]ri|e\.?\s*coli|\bpfas\b|contr[ôo]le\s+sanitaire|\bARS\b|drink", re.I)  # fmt: skip
# not the tap water of a commune: the sea, bathing, bottles, a bill, one's own well, a fountain, the air
NOT = re.compile(
    r"\b(?:mer|plage|baignade|piscine|rivi[èe]re|lac|bassin|aquarium|bouteilles?|min[ée]rale|gazeuse|cristaline|"
    r"evian|vittel|volvic|facture|prix|tarif|co[uû]t|abonnement|compteur|consommation\s+d'eau|"
    r"(?:mon|ma|notre|nos|mes|my|our)\s+(?:puits|forage|citerne|r[ée]cup[ée]rateur|filtre|carafe|adoucisseur|"
    r"bouilloire|cave|jardin)|puits|forage|fontaines?|points?\s+d'eau|bornes?|"
    r"sea|beach|swimming|bottled|bill|price|(?:my|our|a|the)\s+well|fountains?|refill|"
    r"qualit[ée]\s+de\s+l'air|air\s+quality|pollen|eau\s+de\s+(?:cologne|toilette|parfum|javel|rose|coco|pluie|mer)|"
    r"d[ée]g[âa]ts?\s+des\s+eaux|fuite|inondation|s[ée]cheresse|restrictions?)\b",
    re.I,
)
# writing, code, a lesson: the water is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]|dissertation|mail|e-mail|courriel|lettre|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me)\b",
    re.I,
)
# the commune, after « à / de / in / at / for … »: a capitalised name or a known French place
_NAME = (
    r"[A-Za-zÀ-ÿ][\w'À-ÿ]*(?:[ -](?:sur|sous|en|le|la|les|de|du|des|lès|l[ée]s|d'|[A-ZÀ-Ý][\w'À-ÿ]*)"
    r"(?=[\s-]|$|[?!.,]))*(?:-[\w'À-ÿ]+)*"
)
# a lookahead: « dans l'eau de Quimper » reads « l'eau de Quimper » AND « Quimper » (matches may overlap)
_TOWN = re.compile(
    rf"(?=\b(?:[àa]|au|aux|de|du|d'|in|at|for|of|dans|sur|pour)\s+(?:la\s+(?:ville|commune)\s+(?:de\s+|d'))?"
    rf"(?P<x>{_NAME}))"
)
# « qualité de l'eau Roubaix », « eau potable Saint-Malo »: the name right after the words, at the end
_TAIL = re.compile(r"\b(?:robinet|potable|l'eau|water)\s+(?P<x>[A-ZÀ-Ý][\w'À-ÿ-]*(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]*)*)\s*$")
_HEAD_STOP = {"l'eau", "eau", "robinet", "boire", "qualité", "qualite", "the", "tap", "water", "drinking", "chez",
              "moi", "nous", "ma", "mon", "votre", "notre", "france", "ville", "commune", "my", "our", "your"}  # fmt: skip
_STOP = _HEAD_STOP | {"la", "le", "les"}


def commune_in(text: str, skip=None) -> str:
    """The French commune these words name (the last one written), or ''. ``skip``: a candidate the caller knows is
    not a place (« du SP95 » for the fuel prices: a fuel, never a town)."""
    from birds.harness.opendata_intents import _FOREIGN_CITY, _world_city
    from birds.harness.tools.opendata import countries

    t = re.sub(r"[?!.]+\s*$", "", " ".join(str(text or "").replace("’", "'").split()))
    best = ""
    for m in [*_TOWN.finditer(t), *_TAIL.finditer(t)]:
        x = m.group("x").strip(" '-")
        x = re.sub(r"\s+(?:est|is|ok|svp|stp|please|aujourd'hui|today)$", "", x, flags=re.I)
        head = x.split()[0].lower() if x.split() else ""
        if len(x) < 2 or head in _HEAD_STOP or x.lower() in _STOP or (skip is not None and skip(x)):
            continue
        if not (x[:1].isupper() or known_place(x)):
            continue
        if countries.find(x) or _FOREIGN_CITY.search(x) or _world_city(x) or x.lower() in FIRST_NAMES:
            continue
        best = x
    return best


def water(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 200 or not CUE.search(t) or NOT.search(t) or WRITING.search(t):
        return None
    x = commune_in(t)
    if not x:
        return None
    return Intent("water_quality", {"commune": x}, keep_web=False, mode="water")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a water_quality call the model proposed."""
    t = text or ""
    if not VOCAB.search(t):
        return "water: none of the family's words"
    if NOT.search(t):
        return "water false trigger (sea, bottles, a bill, one's own well, a fountain or the air)"
    if WRITING.search(t):
        return "water false trigger (writing, code or a lesson)"
    return ""
