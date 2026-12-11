"""Hints for fuel_prices (birds/harness/tools/opendata/fuel.py): the cheapest stations for a fuel near a French
commune, postcode or address (the government's instant feed of declared prices), asked in the user's own words. The
model decides (catalogue entry ``fuel_prices``); this parser only prefills the clear asks (« prix du gazole à Lyon »,
« station la moins chère près de Nantes pour du SP95 », "cheapest diesel near Lille") and names the known look-alikes:

- the price **over time or on average**: a history, a trend, a forecast, a national or monthly average, why it rises,
  taxes, the barrel (the web's subject, or the statistics');
- the **cost of a trip** or of a fill-up to compute (« 450 km à 6,5 L/100 »: the calculator), a route;
- other energies: heating oil, kerosene, wood, natural gas, electricity, a charging point;
- stations with no price asked (« station-service à Annecy »: the map), a station's opening hours or services;
- writing, code, lessons; another country (« prix de l'essence à Bruxelles »): the feed covers France.

A place is needed (a commune, a five-digit postcode or an address in the words). Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

_FUEL = (r"gazole|gasoil|gas-?oil|diesel|sp\s?9[58](?:[\s-]?e\s?10)?|e\s?10|e\s?85|super[ée]thanol|bio[ée]thanol|"
         r"[ée]thanol|gplc?|carburants?|essence|sans[\s-]plomb|fuel|petrol|unleaded|gasoline|lpg")  # fmt: skip
# « station de ski », « pompe à chaleur » are no fuel stations: the full names only
_STATION = r"stations?[- ]services?|stations?\s+essence|pompes?\s+[àa]\s+essence|gas\s+stations?|petrol\s+stations?|filling\s+stations?"
_PRICE = (r"prix|tarifs?|co[uû]te(?:nt)?|moins\s+ch[èe]re?s?|pas\s+ch[èe]re?s?|meilleur\s+march[ée]|"
          r"cheap(?:est|er)?|prices?|how\s+much|lowest|best\s+deal")  # fmt: skip
# a price word and a fuel (or a station) word, in any order
CUE = re.compile(rf"(?=.*\b(?:{_PRICE})\b)(?=.*\b(?:{_FUEL}|{_STATION})\b)", re.I | re.S)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(rf"\b(?:{_FUEL}|{_STATION}|plein|pump|litre|liter)\b", re.I)
# not the stations' prices of today near a place
NOT = re.compile(
    r"\b(?:[ée]volution|historique|histoire|history|trend|tendance|courbe|graphique|chart|"
    r"hausse|baisse|augment\w*|flamb\w*|diminu\w*|pourquoi|why|pr[ée]visions?|forecast|va-t-il|vont-ils|"
    r"moyen(?:ne)?s?|average|national\w*|en\s+france|in\s+france|europe\w*|record|"
    r"taxes?|ticpe|tva|vat|marges?|baril|barrel|brent|p[ée]trole|crude|oil\s+prices?|opep|opec|"
    r"(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(?:19|20)\d\d|"
    r"en\s+(?:19|20)\d\d|in\s+(?:19|20)\d\d|l'an\s+dernier|l'ann[ée]e\s+derni[èe]re|last\s+year|hier|yesterday|"
    r"le\s+mois\s+dernier|last\s+month|chaque\s+mois|par\s+mois|"
    r"trajets?|trip|itin[ée]raires?|l\s?/\s?100|litres?\s+aux?\s+100|consomm\w+|conso\b|budget|"
    r"fioul|fuel\s+domestique|mazout|heating\s+oil|k[ée]ros[èe]ne|kerosene|jet\s+fuel|bois|granul[ée]s?|pellets?|"
    r"gaz\s+(?:naturel|de\s+ville)|bouteilles?\s+de\s+gaz|[ée]lectricit[ée]|electricity|kwh|"
    r"bornes?\s+de\s+recharge|charging|voitures?\s+[ée]lectriques?|electric\s+cars?|"
    r"horaires?|opening\s+hours|lavage|car\s+wash|gonflage|"
    r"huiles?\s+essentielles?|vanille|parfums?|actions?|bourse|stock|shares?)\b",
    re.I,
)
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]\s+sur|dissertation|mail|e-mail|courriel|lettre|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code\b(?!\s+postal)|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|"
    r"csv|xlsx?|excel|fichiers?|files?|pdf|tableur|spreadsheet|tableau)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:est|sont|fonctionne|marche|se\s+forme|[ée]conomiser|r[ée]duire|payer)|explique\w*|"
    r"c'est\s+quoi|qu'est-ce\s+qu\w*|d[ée]finition|d[ée]finis|que\s+signifie|quelle\s+diff[ée]rence|"
    r"how\s+(?:does|is|do|to)|explain|what\s+is\s+(?:an?\s+|the\s+difference)|what\s+does)\b",
    re.I,
)
_POSTCODE = re.compile(r"(?<![\d-])(\d{5})(?![\d-])")
_NAME = r"[A-ZÀ-Ý][\w'À-ÿ-]*(?:[ -](?:sur|sous|en|le|la|les|de|du|des|lès|[A-ZÀ-Ý][\w'À-ÿ-]*))*"
# "cheapest diesel near Lille", « du gazole vers Annecy »: prepositions the shared commune reader does not know
_NEAR = re.compile(rf"\b(?:near|around|close\s+to|vers|autour\s+de|aux\s+alentours\s+de)\s+(?P<x>{_NAME})")


def fuel_in(text: str) -> str:
    """The fuel these words name (the dataset's key), or '' (« carburant », « le plein »: none named)."""
    from birds.harness.tools.opendata.fuel import fuel_key

    return fuel_key(text)


def _not_a_place(x: str) -> bool:
    """« du SP95 », « du Gazole », « de l'E85 »: a fuel, never a town."""
    return bool(re.fullmatch(rf"(?:{_FUEL}|{_STATION})(?:\s.*)?", x.strip(), re.I)) or bool(re.search(r"\d", x))


def place_in(text: str) -> str:
    """The French address, postcode or commune these words name, or ''."""
    from birds.harness import geo
    from birds.harness.water_intents import commune_in

    t = " ".join(str(text or "").replace("’", "'").split())
    addr = geo.find_address(t)
    if addr:
        return addr
    m = _POSTCODE.search(t)
    if m and not m.group(1).startswith("00") and not re.match(r"\s*(?:euros?|€|litres?|l\b|km)", t[m.end():], re.I):  # fmt: skip
        return m.group(1)
    near = [n.group("x") for n in _NEAR.finditer(t) if not _not_a_place(n.group("x"))]
    if near:
        from birds.harness.opendata_intents import _FOREIGN_CITY, _world_city
        from birds.harness.tools.opendata import countries

        x = near[-1].strip(" '-")
        return "" if countries.find(x) or _FOREIGN_CITY.search(x) or _world_city(x) else x
    return commune_in(t, skip=_not_a_place)


def fuel(text: str, lang: str = "fr") -> Intent | None:
    from birds.harness.risks_intents import abroad

    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or not CUE.search(t) or NOT.search(t) or WRITING.search(t) or HOWTO.search(t):
        return None
    if abroad(t):
        return None
    x = place_in(t)
    if not x:
        return None
    k = fuel_in(t)
    return Intent("fuel_prices", {"place": x, "fuel": k} if k else {"place": x}, keep_web=False, mode="fuel")


def grounded(args: dict, src: str) -> str:
    """'' or why a fuel_prices call is not in the user's words: its place, and its fuel when the words name another."""
    from birds.harness.opendata_route import _grounded, fold_eq

    p = str(args.get("place", ""))
    if not (_grounded(p, src) or fold_eq(p, place_in(src))):
        return "place not in the user's words"
    named, asked = fuel_in(src), fuel_in(args.get("fuel"))
    return "fuel not in the user's words" if named and asked and named != asked else ""


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a fuel_prices call the model proposed."""
    from birds.harness.risks_intents import abroad

    t = text or ""
    if not VOCAB.search(t):
        return "fuel: none of the family's words"
    if NOT.search(t):
        return "fuel false trigger (a history, an average or a forecast, a trip's cost, another energy, opening hours)"
    if WRITING.search(t):
        return "fuel false trigger (writing, code, a file or a lesson)"
    if abroad(t):
        return "fuel false trigger (another country: the feed covers France)"
    if HOWTO.search(t) and not place_in(t):
        return "fuel false trigger (a definition or a how-to with no place)"
    return ""
