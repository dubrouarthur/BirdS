"""Hints for energy_label (birds/harness/tools/opendata/dpe.py): how the energy performance diagnostics (DPE) of a
French commune or postcode spread over the labels A to G (ADEME's open data), asked in the user's own words. The
model decides (catalogue entry ``energy_label``); this parser only prefills the clear asks (« répartition des
étiquettes énergie dans le 75011 », « combien de passoires thermiques à Lille ? », « DPE moyen à Roubaix », "energy
labels in Roubaix") and names the known look-alikes:

- **one dwelling**: an address, « mon DPE », a DPE number. Never: the data hold addresses and Bird only shows
  aggregates of a commune or a postcode;
- the diagnostic itself: its price, a diagnostician, its validity, the law (« un logement G peut-il être loué ? »),
  the method, renovation works and grants;
- the energy label of an appliance, a car or a tyre;
- writing, code, lessons and definitions (« c'est quoi une passoire thermique ? »);
- another country ("EPC ratings in London"): the data cover France.

A place is needed (a commune or a five-digit postcode in the words). Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

CUE = re.compile(
    r"\bdpe\b|\bdiagnostics?\s+de\s+performance\s+[ée]nerg[ée]tique\b|"
    r"\b[ée]tiquettes?\s+(?:[ée]nergie|[ée]nerg[ée]tiques?|dpe|climat)\b|\bclasses?\s+[ée]nerg(?:ie|[ée]tiques?)\b|"
    r"\bpassoires?\s+(?:thermiques?|[ée]nerg[ée]tiques?)\b|\bperformance\s+[ée]nerg[ée]tique\s+des\s+logements\b|"
    r"\blogements?\s+(?:class[ée]s?\s+|[ée]tiquet[ée]s?\s+|en\s+)?[F-G]\b(?:\s+(?:et|ou)\s+G\b)?|"
    r"\benergy\s+(?:performance\s+)?(?:certificates?|labels?|ratings?|class(?:es)?)\b|\bepc\s+(?:ratings?|labels?)\b|"
    r"\b(?:energy|thermal)\s+sieves?\b",
    re.I,
)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(r"\bdpe\b|[ée]tiquette|[ée]nerg|energy|passoire|sieve|\bepc\b|diagnostic|logement|dwelling|"
                   r"housing|thermi|isol|class[ée]", re.I)  # fmt: skip
# one's own dwelling, the diagnostic as a service, the law, works: never the distribution of a place
NOT = re.compile(
    r"\b(?:(?:mon|ma|mes|notre|nos|son|sa|leur|my|our|his|her|their)\s+(?:dpe|logement|appartement|appart|maison|"
    r"studio|bien|immeuble|pavillon|copropri[ée]t[ée]|house|flat|home|apartment|property|epc)|"
    r"refaire|faire\s+(?:faire|r[ée]aliser|[ée]tablir)|r[ée]aliser\s+un|commander|contester|diagnostiqueurs?|"
    r"prix|tarifs?|co[uû]te?|co[uû]tent|devis|validit[ée]|valable|valide|p[ée]rim[ée]|obligatoire|obligation|"
    r"interdi\w+|louer|lou[ée]s?|mise\s+en\s+location|vendre|loi|r[ée]forme|d[ée]cret|gel\s+des\s+loyers|"
    r"calcul\w*|m[ée]thode|seuils?|3cl|travaux|r[ée]nov\w+|aides?|maprimer[ée]nov\w*|isoler|isolation|am[ée]liorer|"
    r"gagner\s+une\s+classe|passer\s+de\s+[A-G]|"
    r"r[ée]frig[ée]rateurs?|frigos?|lave-?(?:linge|vaisselle)|cong[ée]lateurs?|t[ée]l[ée]viseurs?|t[ée]l[ée]|"
    r"ampoules?|pneus?|voitures?|v[ée]hicules?|[ée]lectrom[ée]nager|fours?|s[èe]che-?linge|climatiseurs?|chaudi[èe]res?|"
    r"appliances?|fridges?|washing\s+machines?|dishwashers?|tyres?|tires?|cars?|tv|boilers?|"
    r"cost|price|valid|mandatory|ban(?:ned)?|rent(?:ed|ing)?|sell(?:ing)?|law|grants?|renovat\w+|insulat\w+)\b",
    re.I,
)
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]\s+sur|dissertation|mail|e-mail|courriel|lettre|"
    r"annonce|tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code\b(?!\s+postal)|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|"
    r"csv|xlsx?|excel|fichiers?|files?|pdf|graphiques?|charts?|tableur|spreadsheet)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:lire|est|sont|fonctionne|marche|savoir|conna[îi]tre|trouver|consulter)|pourquoi|explique\w*|"
    r"c'est\s+quoi|qu'est-ce\s+qu\w*|d[ée]finition|d[ée]finis|que\s+signifie|que\s+veut\s+dire|"
    r"how\s+(?:does|is|do|to)|why|explain|what\s+is\s+an?|what\s+does|what\s+are)\b",
    re.I,
)
# a diagnostic's own number (13 characters, « 2159E0123456A »): one dwelling
_DPE_NUMBER = re.compile(r"\b\d{4}[EN]\d{7}[A-Z]\b", re.I)
_POSTCODE = re.compile(r"(?<![\d-])(\d{5})(?![\d-])")


def one_dwelling(text: str) -> bool:
    """An address or a diagnostic's number is written: one dwelling, never looked up."""
    from birds.harness import geo

    t = str(text or "")
    return bool(geo.find_address(t) or geo.looks_like_address(t) or _DPE_NUMBER.search(t))


def place_in(text: str) -> str:
    """The French commune or the five-digit postcode these words name, or ''."""
    from birds.harness.risks_intents import place_in as commune_or_address

    t = " ".join(str(text or "").replace("’", "'").split())
    if one_dwelling(t):
        return ""
    m = _POSTCODE.search(t)
    if m and not (m.group(1).startswith("00") or re.match(r"\s*(?:logements?|dpe|diagnostics?|habitants?|euros?|€|m²|kwh)",
                                                         t[m.end():], re.I)):  # fmt: skip
        return m.group(1)
    x = commune_or_address(t)
    # « DPE à Roubaix en 2024 »: the commune, never the label letter or the acronym read as a name
    return "" if x.upper() in {"DPE", "A", "B", "C", "D", "E", "F", "G", "EPC", "ADEME"} else x


def dpe(text: str, lang: str = "fr") -> Intent | None:
    from birds.harness.risks_intents import abroad

    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or not CUE.search(t) or NOT.search(t) or WRITING.search(t) or HOWTO.search(t):
        return None
    if one_dwelling(t) or abroad(t):
        return None
    x = place_in(t)
    if not x:
        return None
    return Intent("energy_label", {"place": x}, keep_web=False, mode="dpe")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks an energy_label call the model proposed."""
    from birds.harness.risks_intents import abroad

    t = text or ""
    if not VOCAB.search(t):
        return "dpe: none of the family's words"
    if one_dwelling(t):
        return "dpe: one dwelling (an address or a diagnostic number) is never looked up, aggregates only"
    if NOT.search(t):
        return "dpe false trigger (one's own dwelling, the diagnostic's price or validity, the law, works, an appliance)"
    if WRITING.search(t):
        return "dpe false trigger (writing, code or a lesson)"
    if abroad(t):
        return "dpe false trigger (another country: ADEME's data cover France)"
    if HOWTO.search(t) and not place_in(t):
        return "dpe false trigger (a definition or a how-to with no place)"
    return ""
