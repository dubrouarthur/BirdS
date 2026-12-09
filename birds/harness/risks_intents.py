"""Hints for natural_risks (birds/harness/tools/opendata/risks.py): the natural and technological risks known at a
French address or in a French commune (Géorisques), asked in the user's own words. The model decides (catalogue
entry ``natural_risks``); this parser only prefills the clear asks (« risques naturels au 20 avenue de Ségur 75007
Paris », « risque d'inondation à Marseille », "flood risk in Nice") and names the known look-alikes:

- the other « risques »: credit, market, project, psychosocial, health, cyber, a risk analysis to write;
- the news and the live alerts (« séisme au Japon hier », « vigilance crues aujourd'hui »): Géorisques is a
  register of known exposure, never what is happening now;
- insurance and claims (« indemnisation catastrophe naturelle »), prevention how-tos, definitions (« c'est quoi le
  radon ? »), writing and lessons;
- another country (« flood risk in Bangladesh »): the register covers France only.

A place is needed (an address or a commune in the words). Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

# the register's own subjects: natural and technological risks of a place
CUE = re.compile(
    r"\brisques?\s+(?:naturels?|technologiques?|majeurs?|industriels?|sismiques?|miniers?|c[ôo]tiers?|nucl[ée]aires?|"
    r"d'inondations?|de\s+(?:s[ée]ismes?|submersion|crues?|mouvements?\s+de\s+terrain|glissements?\s+de\s+terrain|"
    r"feux?\s+de\s+for[êe]t|radon|retrait[- ]gonflement|avalanches?|rupture\s+de\s+barrage))\b|"
    r"\bzones?\s+(?:inondables?|sismiques?|de\s+sismicit[ée]|[àa]\s+risques?)\b|\binondables?\b|\bsismicit[ée]\b|"
    r"\bradon\b|\bretrait[- ]gonflement\b|\bargiles?\s+gonflantes?\b|\bmouvements?\s+de\s+terrain\b|"
    r"\bcavit[ée]s\s+souterraines\b|\bg[ée]orisques\b|\bsites?\s+seveso\b|\bseveso\b|\bicpe\b|"
    r"\brisques?\s+(?:pr[èe]s\s+de\s+chez\s+moi|autour\s+de\s+chez\s+moi|de\s+mon\s+(?:adresse|quartier|terrain)|"
    r"de\s+ma\s+(?:commune|maison|ville|rue))\b|"
    r"\bexpos[ée]e?s?\s+(?:aux?|[àa]\s+(?:des|un|une))\s+(?:risques?|inondations?|s[ée]ismes?|avalanches?|crues?)\b|"
    r"\b(?:flood|seismic|earthquake|landslide|avalanche|wildfire|radon|subsidence)\s+(?:risks?|zones?|hazards?|"
    r"exposure)\b|\bnatural\s+(?:risks?|hazards?)\b|\bflood[- ]?(?:plain|prone)\b|\brisk\s+of\s+(?:flood(?:ing|s)?|"
    r"earthquakes?|landslides?)\b|\bindustrial\s+(?:risks?|hazards?)\b",
    re.I,
)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(r"risqu|risk|hazard|inond|flood|s[ée]ism|seism|earthquake|sismi|radon|argile|clay|terrain|"
                   r"landslide|cavit|avalanche|seveso|icpe|industri|nucl[ée]|g[ée]orisques|submersion|"
                   r"feux?\s+de\s+for[êe]t|wildfire|expos|pollu|barrage|minier|c[ôo]tier|danger", re.I)  # fmt: skip
# not the register of a place's known exposure
NOT = re.compile(
    r"\b(?:risques?\s+(?:de\s+)?(?:cr[ée]dit|march[ée]|change|taux|liquidit[ée]|contrepartie|projet|psychosociaux|"
    r"professionnels?|cardiaques?|cardiovasculaires?|sanitaires?|juridiques?|financiers?|op[ée]rationnels?|cyber\w*|"
    r"informatiques?|pays|d'entreprise|m[ée]tier)|gestion\s+des\s+risques|analyse\s+de\s+risques?|"
    r"matrice\s+des?\s+risques?|cartographie\s+des\s+risques|risk\s+(?:management|matrix|register|assessment)|"
    r"(?:credit|market|project|cyber)\s+risk|investir|investissements?|bourse|placements?|invest(?:ing|ment)s?|"
    r"vigilance|alerte|m[ée]t[ée]o|en\s+cours|en\s+ce\s+moment|actuellement|aujourd'hui|hier|ce\s+matin|ce\s+soir|"
    r"cette\s+nuit|cette\s+semaine|derni[èe]res?\s+heures|actualit[ée]s?|vient\s+d'avoir\s+lieu|bilan|victimes?|"
    r"today|yesterday|right\s+now|currently|latest|news|tonight|"
    r"assurances?|assureur|indemnis\w*|sinistres?|franchise|catnat|catastrophe\s+naturelle|insurance|claim|"
    r"prix|tarifs?|co[uû]t|devis|travaux|"
    r"detecteur|d[ée]tecteurs?|kit|mesurer\s+le\s+radon|dosim[èe]tres?)\b",
    re.I,
)
# writing, code, a lesson or a definition: the risk is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]\s+sur|dissertation|mail|e-mail|courriel|lettre|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|plan\s+de\s+pr[ée]vention)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:se\s+prot[ée]ger|se\s+pr[ée]parer|r[ée]agir|[ée]vacuer|se\s+forme|fonctionne|mesure\w*|"
    r"r[ée]duire|faire)|pourquoi|explique\w*|c'est\s+quoi|qu'est-ce\s+qu|d[ée]finition|d[ée]finis|que\s+faire|"
    r"how\s+(?:does|is|do|to)|why|explain|what\s+is|what's|what\s+are|what\s+to\s+do)\b",
    re.I,
)
# « Roubaix est-elle en zone inondable ? », « Nice : zone sismique ? »: the commune first
_HEAD = re.compile(r"^(?P<x>[A-ZÀ-Ý][\w'À-ÿ-]*(?:[ -](?:sur|sous|en|le|la|les|de|du|des|lès|[A-ZÀ-Ý][\w'À-ÿ-]*))*)"
                   r"(?:\s*[:,]\s|\s+(?:est|is|se\s+trouve|a-t-elle|a-t-il)\b)")  # fmt: skip
_HEAD_STOP = {"est", "is", "ma", "mon", "notre", "la", "le", "les", "cette", "ce", "y", "il", "elle", "je", "quels",
              "quelles", "quel", "quelle", "what", "which", "the", "my", "our", "this", "risque", "risques", "zone"}


def place_in(text: str) -> str:
    """The French address or commune these words name, or '' (a foreign town is none)."""
    from birds.harness import geo
    from birds.harness.water_intents import commune_in

    t = " ".join(str(text or "").replace("’", "'").split())
    addr = geo.find_address(t)
    if addr:
        return addr
    x = commune_in(t)
    if x:
        return x
    m = _HEAD.match(t)
    if m:
        from birds.harness.opendata_intents import _FOREIGN_CITY, _world_city
        from birds.harness.tools.opendata import countries

        x = m.group("x").strip(" '-")
        if x.split()[0].lower() not in _HEAD_STOP and not (countries.find(x) or _FOREIGN_CITY.search(x)
                                                           or _world_city(x)):  # fmt: skip
            return x
    return ""


def abroad(text: str) -> bool:
    """A foreign country or city is named (« flood risk in Bangladesh », « zone sismique de Tokyo »)."""
    from birds.harness import clock
    from birds.harness.opendata_intents import _FOREIGN_CITY, _world_city
    from birds.harness.tools.opendata import countries

    t = str(text or "")
    if _FOREIGN_CITY.search(t):
        return True
    for m in re.finditer(r"\b(?:[àa]|au|aux|en|de|du|d'|in|of|for|at)\s+(?:the\s+|la\s+|le\s+|l')?"
                         r"([A-ZÀ-Ý][\w'À-ÿ-]+(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]+)?)", t):  # fmt: skip
        x = m.group(1)
        got = countries.find(x)
        land = clock.COUNTRIES.get(clock.fold(x))
        if (got and "FR" not in got) or (land and land["cc"] != "FR") or _world_city(x):
            return True
    return False


def risks(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or not CUE.search(t) or NOT.search(t) or WRITING.search(t) or HOWTO.search(t):
        return None
    if abroad(t):
        return None
    x = place_in(t)
    if not x:
        return None
    # an address wins over the map (opendata_intents.merge): the map alone would say nothing of the risks
    return Intent("natural_risks", {"place": x}, keep_web=False, mode="address")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a natural_risks call the model proposed."""
    t = text or ""
    if not VOCAB.search(t):
        return "risks: none of the family's words"
    if NOT.search(t):
        return "risks false trigger (another kind of risk, the news or a live alert, insurance, a price)"
    if WRITING.search(t):
        return "risks false trigger (writing, code or a lesson)"
    if abroad(t):
        return "risks false trigger (another country: Géorisques covers France)"
    if HOWTO.search(t) and not place_in(t):
        return "risks false trigger (a definition or a how-to with no place)"
    return ""
