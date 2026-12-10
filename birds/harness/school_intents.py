"""Hints for find_school (birds/harness/tools/opendata/schools.py): the schools of a French commune or postcode, from
the Ministry of Education's directory, asked in the user's own words. The model decides (catalogue entry
``find_school``); this parser only prefills the clear asks (« les collèges de Roubaix », « écoles maternelles à
Annecy », « lycées publics à Brest », "high schools in Lille") and names the known look-alikes:

- the **school holidays** and the school calendar (work_calendar), the start of term;
- a **ranking or an opinion**: the best lycée, exam results, a school's level or reputation (the directory has none);
- the **catchment area** (« de quel collège dépend ma rue ? »), enrolment, a derogation: decided locally, not written
  in the directory;
- higher education and other « écoles » (business, engineering, driving, music, ski), the Collège de France, the
  electoral college;
- one named school (« le lycée Henri-IV »: the encyclopedia or the map), schools « near me » or on a map (the map);
- jobs, canteen menus, strikes, programmes; writing, code, lessons; another country.

Bare « écoles à Versailles » stays the map's ask (find_places), as before this card: the parser reads « écoles »
only with their kind or sector (« maternelles », « publiques »…); the model may still choose the directory.

A place is needed (a commune or a five-digit postcode in the words). Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

CUE = re.compile(
    r"\b(?:coll[èe]ges|lyc[ée]es)\b|"
    r"\b[ée]coles\s+(?:maternelles?|[ée]l[ée]mentaires?|primaires?|publiques?|priv[ée]es?)\b|\bmaternelles\b|"
    r"\b[ée]tablissements\s+scolaires\b|\bannuaire\s+(?:de\s+l'[ée]ducation|des\s+(?:[ée]coles|[ée]tablissements))\b|"
    r"\b(?:combien\s+(?:de|d')|quels?|quelles?|liste\s+des)\s+(?:coll[èe]ges?|lyc[ée]es?|[ée]coles?\s+(?:maternelles?|"
    r"[ée]l[ée]mentaires?|primaires?))\b|"
    r"\b(?:middle|high|primary|elementary|nursery|secondary|state|private|public)\s+schools\b",
    re.I,
)
# the family's vocabulary, wider than CUE: the veto only refuses a call whose words hold none of it
VOCAB = re.compile(r"[ée]coles?\b|coll[èe]ges?\b|lyc[ée]es?\b|maternelles?\b|scolaire|scolaris|schools?\b|"
                   r"[ée]tablissements?\b|annuaire|\buai\b|primaires?\b|[ée]l[ée]mentaires?\b", re.I)  # fmt: skip
NOT = re.compile(
    r"\b(?:vacances|cong[ée]s|calendrier|rentr[ée]e|jours?\s+f[ée]ri[ée]s?|holidays?|term\s+dates?|half[- ]term|zone\s+[abc]|"
    r"classements?|class[ée]s?\b|meilleure?s?|palmar[èe]s|r[ée]sultats?|taux\s+de\s+r[ée]ussite|bac(?:calaur[ée]at)?|"
    r"brevet|mentions?|ips|ival|r[ée]putation|avis|niveau|bons?\b|bonnes?\b|best|top|rank\w*|results?|rated|ratings?|"
    r"good|league\s+tables?|"
    r"carte\s+scolaire|sectorisation|secteur\s+(?:scolaire|de\s+recrutement)|d[ée]pend\w*|rattach\w*|d[ée]rogation|"
    r"inscri\w+|affectation|affelnet|parcoursup|catchment|enrol\w*|admissions?|"
    r"[ée]coles?\s+(?:de\s+(?:commerce|musique|danse|conduite|ski|langues?|voile|cuisine|management|design|mode)|"
    r"d'(?:ing[ée]nieurs?|art|architecture|infirmi\w+)|sup[ée]rieures?|normales?|doctorales?|polytechnique|des\s+mines|"
    r"nationales?|hôteli[èe]res?|hoteli[èe]res?)|grandes\s+[ée]coles|auto-?[ée]coles?|universit\w+|facult[ée]s?|"
    r"pr[ée]pas?|cpge|bts|iut|business\s+schools?|driving\s+schools?|law\s+schools?|medical\s+schools?|"
    r"art\s+schools?|language\s+schools?|summer\s+schools?|boarding\s+schools?|universit(?:y|ies)|"
    r"coll[èe]ge\s+de\s+france|coll[èe]ges?\s+[ée]lectora\w+|electoral\s+college|coll[èe]ge\s+des\s+\w+|"
    r"recrut\w+|emplois?|postes?|profs?|professeurs?|enseignants?|salaires?|jobs?|teachers?|hiring|"
    r"horaires?|cantines?|menus?|uniformes?|programmes?|r[ée]formes?|gr[èe]ves?|harc[èe]lement|t[ée]l[ée]phones?\s+portables?|"
    r"co[uû]te?|co[uû]tent|prix|tarifs?|frais\s+de\s+scolarit[ée]|fees?|cost|"
    r"cartes?|plans?|map|itin[ée]raires?|trajets?|pr[èe]s\s+d[e']\s*(?:chez|moi|ici|nous)|autour\s+de\s+(?:moi|nous|chez)|"
    r"les?\s+plus\s+proches?|near\s+(?:me|here|us)|nearby|nearest|closest|"
    r"histoire|history|architecture|fond[ée]e?s?)\b",
    re.I,
)
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]\s+sur|dissertation|mail|e-mail|courriel|lettre|"
    r"tradui\w*|translat\w*|draft|write|essay|r[ée]sum\w*|summari[sz]\w*|pr[ée]sentation|diapo\w*|slides?|"
    r"script|python|code\b(?!\s+postal)|fonction|function|quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|"
    r"csv|xlsx?|excel|fichiers?|files?|pdf|graphiques?|charts?|tableur|spreadsheet)\b",
    re.I,
)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:choisir|inscrire|fonctionne|marche|trouver|changer|sont|est)|pourquoi|explique\w*|"
    r"c'est\s+quoi|qu'est-ce\s+qu\w*|d[ée]finition|d[ée]finis|que\s+signifie|quelle\s+diff[ée]rence|"
    r"how\s+(?:does|is|do|to)|why|explain|what\s+is\s+an?|what\s+does|what\s+are)\b",
    re.I,
)
_POSTCODE = re.compile(r"(?<![\d-])(\d{5})(?![\d-])")
_WORDS = {"college": r"coll[eè]ges?|middle\s+schools?", "lycee": r"lyc[eé]es?|high\s+schools?|sixth\s+forms?",
          "maternelle": r"maternelles?|nursery\s+schools?|pre-?schools?|kindergartens?",
          "elementaire": r"[eé]l[eé]mentaires?|elementary\s+schools?",
          "ecole": r"[eé]coles?|primaires?|primary\s+schools?"}  # fmt: skip
_NOT_A_PLACE = re.compile(r"(?:coll[eè]ges?|lyc[eé]es?|[eé]coles?|maternelles?|[eé]tablissements?|schools?|annuaire|"
                          r"l'[eé]ducation|[eé]ducation)\b.*", re.I)  # fmt: skip


def kind_in(text: str) -> str:
    """The one kind of school these words ask for, or '' (« collèges et lycées »: every kind)."""
    t = str(text or "")
    found = {k for k, pat in _WORDS.items() if re.search(rf"\b(?:{pat})\b", t, re.I)}
    if found & {"maternelle", "elementaire"}:
        found.discard("ecole")  # « écoles maternelles »: the narrower kind
    if found == {"maternelle", "elementaire"}:
        return "ecole"  # « écoles maternelles et élémentaires »: both, as the directory groups them
    return found.pop() if len(found) == 1 else ""


def sector_in(text: str) -> str:
    from birds.harness.tools.opendata.schools import sector_key

    return sector_key(text)


def place_in(text: str) -> str:
    """The French commune or the five-digit postcode these words name, or '' (never an address)."""
    from birds.harness.water_intents import commune_in

    t = " ".join(str(text or "").replace("’", "'").split())
    m = _POSTCODE.search(t)
    if m and not m.group(1).startswith("00") and not re.match(r"\s*(?:[ée]l[èe]ves|habitants?|euros?|€)", t[m.end():], re.I):  # fmt: skip
        return m.group(1)
    x = commune_in(t, skip=lambda c: bool(_NOT_A_PLACE.fullmatch(c.strip())))
    if x:
        return x
    from birds.harness.risks_intents import _HEAD, _HEAD_STOP

    h = _HEAD.match(t)  # « Roubaix : quels collèges ? »
    if h:
        from birds.harness.opendata_intents import _FOREIGN_CITY, _world_city
        from birds.harness.tools.opendata import countries

        x = h.group("x").strip(" '-")
        if x.split()[0].lower() not in _HEAD_STOP and not _NOT_A_PLACE.fullmatch(x) and not (
                countries.find(x) or _FOREIGN_CITY.search(x) or _world_city(x)):  # fmt: skip
            return x
    return ""


def args_in(text: str) -> dict | None:
    x = place_in(text)
    if not x:
        return None
    out = {"place": x}
    k, s = kind_in(text), sector_in(text)
    if k:
        out["kind"] = k
    if s:
        out["sector"] = s
    return out


def school(text: str, lang: str = "fr") -> Intent | None:
    from birds.harness import geo
    from birds.harness.risks_intents import abroad

    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 240 or not CUE.search(t) or NOT.search(t) or WRITING.search(t) or HOWTO.search(t):
        return None
    if abroad(t) or geo.find_address(t):  # an address asks for the catchment area or the nearest: never prefilled
        return None
    args = args_in(t)
    return Intent("find_school", args, keep_web=False, mode="schools") if args else None


def grounded(args: dict, src: str) -> str:
    """'' or why a find_school call is not in the user's words: its place, then a kind or a sector they did not name."""
    from birds.harness.opendata_route import _grounded, fold_eq
    from birds.harness.tools.opendata.schools import kind_key, sector_key

    p = str(args.get("place", ""))
    if not (_grounded(p, src) or fold_eq(p, place_in(src))):
        return "place not in the user's words"
    k = kind_key(args.get("kind"))
    if k and not re.search(rf"\b(?:{_WORDS[k]})\b", src, re.I):
        return "kind of school not in the user's words"
    s = sector_key(args.get("sector"))
    return "sector not in the user's words" if s and sector_in(src) != s else ""


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks a find_school call the model proposed."""
    from birds.harness.risks_intents import abroad

    t = text or ""
    if not VOCAB.search(t):
        return "schools: none of the family's words"
    if NOT.search(t):
        return ("schools false trigger (holidays, a ranking or results, the catchment area, higher education, jobs, "
                "a map or the nearest one)")
    if WRITING.search(t):
        return "schools false trigger (writing, code, a file or a lesson)"
    if abroad(t):
        return "schools false trigger (another country: the directory covers France)"
    if HOWTO.search(t) and not place_in(t):
        return "schools false trigger (a definition or a how-to with no place)"
    return ""
