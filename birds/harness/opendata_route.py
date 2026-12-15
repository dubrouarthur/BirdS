"""The model router's checks for the open-data modules (catalogue entries in ``catalog.py``, family "opendata").

Same contract as the other modules in ``router.py``: an argument the model wrote must be GROUNDED in the user's words
(or the previous turn's context), and a known false-trigger family can VETO a module, but only when the open-data
parser of these words does not start the same tool itself (``opendata_intents.detect``). The parsers are hints and
a fallback; they never decide alone when the router answered. Pure functions, no I/O.
"""

from __future__ import annotations

import re
from datetime import date

from birds.opendata_schemas import OPENDATA_NAMES

NAMES = frozenset(OPENDATA_NAMES)


def _grounded(value: str, *sources: str) -> bool:
    from birds.harness.router import grounded

    return grounded(value, *sources)


def _country_codes(text: str) -> set[str]:
    """ISO codes of the countries a text names (« Allemagne », « Germany », « zone euro »), 1 to 3 words at a time."""
    from birds.harness.tools.opendata import countries

    words = re.findall(r"[\w'-]+", text or "")
    out: set[str] = set()
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            out |= set(countries.find(" ".join(words[i : i + n])) or [])
    return out


def ground(call, text: str, context: str) -> str:
    """'' when the call's arguments come from the user's words, else why not."""
    from birds.harness import opendata_intents as O
    from birds.harness.tools.opendata import calendar as cal
    from birds.harness.tools.opendata import countries
    from birds.harness.tools.opendata.places_fr import where as fr_where

    a, src = call.args, (text or "") + " " + (context or "")
    if call.tool == "work_calendar" and str(a.get("school") or "").strip():
        return _ground_school(a, src)
    if call.tool == "work_calendar":
        years = set(re.findall(r"\b(?:19|20)\d\d\b", src))
        got = re.match(r"((?:19|20)\d\d)", str(a.get("period", "")))
        if got and years and got.group(1) not in years:
            return "year not in the user's words"
        try:
            cal.parse_period(str(a["period"]), date.today())
        except Exception:
            return "period is not a year, a month or a date"
        if a.get("add_days") and not O._WORKDAYS.search(src):
            return "working days not in the user's words"  # a bare « J+30 » counts calendar days
        if str(a.get("until") or "").strip():  # the working days between two dates
            try:
                if cal.parse_period(str(a["until"]), date.today())[0] != "day":
                    raise ValueError
            except Exception:
                return "until is not a date"
            if not O._WORKDAYS.search(src):
                return "working days not in the user's words"  # « combien de jours entre… »: calendar days, a sum
        z = str(a.get("zone") or "")
        if z and cal.zone_of(z) not in ("metropole", "") and cal.zone_of(z) != cal.zone_of(O._zone_words(src)):
            if not _grounded(z, src):
                return "zone not in the user's words"
        return ""
    if call.tool == "get_statistics":
        for p in [x.strip() for x in str(a.get("places") or "").split(",") if x.strip()]:
            codes = set(countries.find(p) or [])
            if not (_grounded(p, src) or (codes and codes & _country_codes(src))):
                return "place not in the user's words"
        since = str(a.get("since") or "")
        if re.fullmatch(r"(?:19|20)\d\d", since) and since not in src:
            return "first year not in the user's words"
        return ""
    if call.tool == "find_tenders":
        if not _grounded(a["query"], src):
            return "query not in the user's words"
        if re.match(r"(?i:qu[ei]|qu'|dont|o[uù]|that|which|who)\b", str(a["query"]).strip()):
            return "query is a relative clause, not a subject"
        w = str(a.get("where") or "")
        if w and not (_grounded(w, src) or (fr_where(w)[1] and fr_where(w)[1] == fr_where(src)[1])):
            return "where not in the user's words"
        return ""
    if call.tool == "find_papers":
        q = a["query"]
        doi = O._RX_DOI.search(q)
        if doi:
            return "" if doi.group(0).lower().rstrip(".,;") in src.lower() else "DOI not in the user's words"
        return "" if _grounded(q, src) else "query not in the user's words"
    if call.tool == "lookup_entity":
        # « qui est georges pompidoo » → « Georges Pompidou »: the model writes the name corrected; a word one or two
        # letters from one the user typed is theirs (never a different name: ``near_twin``)
        return "" if _grounded(a["name"], src) or near_grounded(a["name"], src) else "name not in the user's words"
    if call.tool == "find_commune":
        return "" if _grounded(a["name"], src) else "name not in the user's words"
    if call.tool == "about_bird":  # an enum, nothing copied: the family's words are checked by the veto
        from birds.harness.about_intents import CUE

        return "" if CUE.search(src) else "none of Bird's names in the user's words"
    if call.tool == "get_quote":
        return _ground_quote(a, src)
    if call.tool == "plot_function":
        return ground_plot(a, text, context)
    if call.tool == "draw_scene":  # Bird's drawings (draw_intents.py): the subject in the user's words
        from birds.harness.draw_intents import ground as ground_draw

        return ground_draw(a, text, context)
    if call.tool == "make_diagram":  # Bird's diagrams (diagram_intents.py): the subject in the user's words
        from birds.harness.diagram_intents import ground as ground_diagram

        return ground_diagram(a, text, context)
    if call.tool == "make_qr":  # a QR code: every value the model wrote is one the user typed (qr_intents.py)
        from birds.harness.qr_intents import ground as ground_qr

        return ground_qr(a, text, context)
    if call.tool == "connect_mcp":  # an MCP connector: its name or address is one the person wrote (connector_intents.py)
        from birds.harness.connector_intents import ground as ground_connector

        return ground_connector(a, text)
    if call.tool == "check_identifier":
        from birds.harness.identifier_intents import grounded

        return "" if grounded(str(a.get("value", "")), src) else "identifier not in the user's words"
    if call.tool == "groundwater_level":
        from birds.harness.groundwater_intents import grounded as groundwater_grounded

        return groundwater_grounded(a, src)
    if call.tool == "station_traffic":
        from birds.harness.station_intents import grounded as station_grounded

        return station_grounded(a, src)
    if call.tool == "water_quality":
        from birds.harness.water_intents import commune_in

        c = str(a.get("commune", ""))
        # « eau potable à st malo » → « Saint-Malo »: the name the user wrote, or the one the parser reads there
        return "" if _grounded(c, src) or fold_eq(c, commune_in(src)) else "commune not in the user's words"
    if call.tool == "air_quality":  # the place in the user's words (air_intents.py)
        from birds.harness.air_intents import place_in as air_place

        p = str(a.get("place", ""))
        return "" if _grounded(p, src) or fold_eq(p, air_place(src)) else "place not in the user's words"
    if call.tool == "natural_risks":  # the address or the commune in the user's words (risks_intents.py)
        from birds.harness.risks_intents import place_in as risks_place

        p = str(a.get("place", ""))
        return "" if _grounded(p, src) or fold_eq(p, risks_place(src)) else "place not in the user's words"
    if call.tool == "energy_label":  # the commune or the postcode in the user's words (dpe_intents.py)
        from birds.harness.dpe_intents import place_in as dpe_place

        p = str(a.get("place", ""))
        return "" if _grounded(p, src) or fold_eq(p, dpe_place(src)) else "place not in the user's words"
    if call.tool == "fuel_prices":  # the place, and the fuel when the words name one (fuel_intents.py)
        from birds.harness.fuel_intents import grounded as fuel_grounded

        return fuel_grounded(a, src)
    if call.tool == "find_school":  # the place, the kind and the sector in the user's words (school_intents.py)
        from birds.harness.school_intents import grounded as school_grounded

        return school_grounded(a, src)
    if call.tool == "find_medicine":  # every word of the name is the user's (medicine_intents.py)
        from birds.harness.medicine_intents import grounded as medicine_grounded

        return "" if medicine_grounded(str(a.get("name", "")), src) else "medicine name not in the user's words"
    if call.tool == "find_demarche":  # the need in the user's words (demarches_intents.py)
        from birds.harness.demarches_intents import grounded as demarche_grounded

        return "" if demarche_grounded(str(a.get("query", "")), src) else "need not in the user's words"
    if call.tool == "find_recipe":  # the dish and the servings in the user's words (recipe_intents.py)
        from birds.harness.recipe_intents import ground as ground_recipe

        return ground_recipe(a, src)
    if call.tool == "get_brief":  # the morning brief (brief_intents.py): a town only when the user named it
        from birds.harness.brief_intents import ground as ground_brief

        return ground_brief(a, src)
    if call.tool == "route_travel":
        for k in ("from", "to"):
            if not _grounded(str(a.get(k, "")), src):
                return f"{k} not in the user's words"
        mode = str(a.get("mode") or "")
        # « car » is the default; on foot or by bike must be said (« à pied », « vélo », « walking »)
        if mode in ("pedestrian", "bike") and O.route_mode(src) != mode:
            return "mode not in the user's words"
        return ""
    return ""


def fold_eq(a: str, b: str) -> bool:
    from birds.harness.router import fold

    return bool(a and b) and fold(a) == fold(b)


def _curve_prints(expr: str) -> list[tuple] | None:
    """Each curve of ``expr`` by its values at a few fixed points: « x^2 - 4*x + 3 » is « x² − 4x + 3 »."""
    import math

    from birds.harness import plotmath as P

    try:
        curves = P.read_curves(expr)
    except P.PlotError:
        return None
    out = []
    for c in curves:
        var = {"cartesian": "x", "parametric": "t", "polar": "θ"}[c.kind]
        vals = tuple(round(v, 6) if math.isfinite(v) else None for t in c.trees
                     for v in (P.compile_fn(t, var)(p) for p in (0.37, 1.13, 2.71, 0.05, 4.4)))  # fmt: skip
        out.append((c.kind, vals))
    return out


def ground_plot(a: dict, text: str, context: str) -> str:
    """The formulas the model wrote are ones the user's words hold (same values, whatever the notation), its bounds
    and point are numbers the user wrote (or the usual defaults), and a log axis or the derivative was asked."""
    from birds.harness import plot_intents as PI

    src = (text or "") + " " + (context or "")
    mine = _curve_prints(str(a.get("expr", "")))
    if not mine:
        return "expr is not a formula Bird draws"
    theirs: list[tuple] = []
    for words in (text or "", context or ""):
        found, _ = PI.curves_in(words)
        for f in found:
            theirs += _curve_prints(f) or []
    if not theirs:  # « montre-moi sin(x) sur une période »: the whole message read as formulas
        for piece in PI.spans(src):
            theirs += _curve_prints(piece) or []
    if any(c not in theirs for c in mine):
        return "formula not in the user's words"
    said = PI.numbers_in(src) | PI.DEFAULT_BOUNDS
    from birds.harness import plotmath as P

    try:
        rng = P.read_range(str(a.get("range") or "")) if a.get("range") else None
        at = P.read_number(str(a["at"]).split("=")[-1]) if a.get("at") else None
    except P.PlotError:
        return "range or point is not a number"
    if rng and any(round(abs(v), 9) not in said for v in rng):
        return "range not in the user's words"
    if at is not None and round(abs(at), 9) not in said:
        return "point not in the user's words"
    if str(a.get("scale") or "linear") != "linear" and not re.search(r"\blog", src, re.I):
        return "log scale not in the user's words"
    if a.get("derivative") == "yes" and not PI._DERIV.search(src):
        return "derivative not in the user's words"
    return ""


def near_twin(a: str, b: str) -> bool:
    """Two words of 4 letters or more that differ by a typo (« pompidoo » / « pompidou », « emanuel » /
    « emmanuel »): same first letter, length within 2, similarity 0.8 or more."""
    from difflib import SequenceMatcher

    if a == b:
        return True
    if len(a) < 4 or len(b) < 4 or a[0] != b[0] or abs(len(a) - len(b)) > 2:
        return False
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def near_grounded(value: str, src: str) -> bool:
    """Every word of ``value`` is one of the user's words or its near twin (a misspelt proper name)."""
    from birds.harness.router import _LINK_WORDS, fold

    words = [w for w in fold(value).split() if w not in _LINK_WORDS]
    pool = set(fold(src).split())
    if bool(words) and all(any(near_twin(w, p) for p in pool) for w in words):
        return True
    # « un mainecoon » → « Maine Coon »: the name typed as one word (two words at most, joined, near the user's)
    joined = "".join(fold(value).split())
    return 1 < len(words) <= 2 and len(joined) >= 6 and any(near_twin(joined, p) for p in pool)


def _ground_school(a: dict, src: str) -> str:
    """School holidays: the user's words name the school calendar, and the zones the model wrote are theirs (or the
    three zones of mainland France when they named none)."""
    from birds.harness import opendata_intents as O
    from birds.harness.tools.opendata import school
    from birds.harness.tools.opendata.school_card import window

    if not O.school_cue(src) and not re.search(r"\bvacances\b|\bschool\b|scolaire|\brentr[ée]e\b", src, re.I):
        return "school holidays not in the user's words"
    keys, _ = school.zones_of(str(a["school"]))
    if not keys:
        return "not a school zone"
    want, _ = school.zones_of(O._school_zone(src))
    if set(keys) != set(want) and not _grounded(str(a["school"]), src):
        return "school zone not in the user's words"
    years = set(re.findall(r"\b(?:19|20)\d\d\b", src))
    got = re.match(r"((?:19|20)\d\d)", str(a.get("period", "")))
    if got and years and got.group(1) not in years and str(int(got.group(1)) + 1) not in years:
        return "year not in the user's words"
    try:
        window(str(a.get("period") or ""), date.today())
    except Exception:
        return "period is not a year, a school year, a month or a date"
    return ""


def _ground_quote(a: dict, src: str) -> str:
    """Each instrument the model wrote must be one the user's words name (a listed name, a ticker, a currency)."""
    from birds.harness.finance_intents import _fx_words
    from birds.harness.tools.opendata import finance, markets

    try:
        insts = finance.instruments_of(a)
    except Exception:
        return "not a listed instrument"
    named = {i.key for i in markets.find_all(src)}
    for i in insts:
        if i.kind == "fx":
            words = markets.fx_pair(_fx_words(src))
            if not (words and {words.base, words.currency} >= {i.base, i.currency} - {"EUR"}):
                return "currency not in the user's words"
        elif i.key not in named and (i.kind == "crypto" or not _grounded(i.name, src)):
            # a coin is named only as find_all reads it: « Bitcoin Cash » is not Bitcoin
            return "instrument not in the user's words"
    return ""


# writing or the user's own data: the open-data words are context there, never a card
_OWN_DATA = re.compile(r"\b(?:nos|notre|mes|mon|ma|our|my)\s+(?:chiffres|ventes|clients?|fichier|donn[ée]es|"
                       r"[ée]quipe|publications?|campagne|cible|entreprise|soci[ée]t[ée]|bo[iî]te|site|appli\w*|"
                       r"sales|figures|data|team|churn|campaign|company)\b|\bpopulation\s+cible|"
                       r"\btarget\s+(?:audience|population)", re.I)  # fmt: skip


# the family's own vocabulary: a module whose words are absent from the request is a made-up trigger
_CUES = {
    "work_calendar": re.compile(
        r"f[ée]ri|ouvr[ée]s?\b|ouvrables?|holiday|working\s+days?|business\s+days?|weekdays?|\bJ\s*\+\s*\d|"
        r"quel\s+jour|what\s+day|tombe|p[âa]ques|ascension|pentec[ôo]te|toussaint|no[ëe]l|armistice|assomption|"
        r"easter|christmas|whit|calendrier|calendar|\bpont\b|vacances|scolaire|school|rentr[ée]e|half[- ]term|"
        r"\bzones?\s+[abc]\b|\bclasses?\b|reprise\s+des\s+cours|reprennent\s+les\s+cours",
        re.I,
    ),
    "lookup_entity": re.compile(r".", re.S),  # a proper name is enough (checked below)
    "about_bird": re.compile(r".", re.S),  # checked by about_intents.veto
    "get_statistics": re.compile(
        r"ch[ôo]mage|unemploy|inflation|prix\s+[àa]\s+la\s+consommation|\bpib\b|\bgdp\b|croissance|growth|"
        r"population|habitants|inhabitants|[ée]lectricit[ée]|electricity|export|cr[ée]ations?\s+d'entreprises|"
        r"start-?ups|statisti|eurostat|insee|banque\s+mondiale|world\s+bank",
        re.I,
    ),
    "find_tenders": re.compile(
        r"appels?\s+d'offres?|\bAO\b|march[ée]s?\s+publics?|consultations?\s+publiques?|"
        r"commande\s+publique|boamp|tenders?",
        re.I,
    ),
    # a scholarly word, never a bare « recherche » / « article » / « publié » / « works »: « relance la recherche sur
    # la Star Academy et ses audiences » is a web search, « les audiences publiées par Médiamétrie » a news question
    # (live 04/12/2026: a 6-paper OpenAlex card on a TV-audience question). The field's own phrasings stay open
    # (review 04/12/2026): « quoi de neuf dans la recherche sur Alzheimer », « état de la recherche sur la fusion »,
    # « les derniers articles de Yann LeCun », « qu'est-ce qui a été publié sur le covid long », « what does the
    # research say about … »; only « (re)lance / refais / fais une recherche » is a web search.
    "find_papers": re.compile(
        r"\b(?:dans|de|en|sur|o[uù]\s+en\s+est)\s+la\s+recherche\s+(?:sur|en|contre|autour|concernant)\b|"
        r"\barticles?\s+(?:publi[ée]s?\s+)?(?:de|d['’]|par|by|of|from)\s*(?-i:[A-Z])|"
        r"\b(?:a\s+[ée]t[ée]|ont\s+[ée]t[ée]|est|sont|was|been|has|have)\s+publi(?:[ée]e?s?|shed)\s+(?:sur|on|about)\b|"
        r"\bresearch\s+(?:says?|shows?|tells?|suggests?|finds?|found)\b|"
        r"articles?\s+(?:scientifi|de\s+recherche|acad|de\s+revue|peer|relu)|(?:scholarly|journal|research|"
        r"scientific|academic)\s+(?:articles?|papers?)|publications?|publi[ée]e?s?\s+dans\s+(?:une\s+|des\s+|la\s+)?"
        r"(?:revue|journal|nature|science|the\s+lancet)|published\s+in|[ée]tudes?|papers?|scientifi|"
        r"acad[ée]mi(?:que|c)|universitaires?|travaux\s+de\s+recherche|recherches?\s+(?:scientifi|acad|universit|"
        r"m[ée]dical|clinique|r[ée]centes?)|\b(?:quelles|derni[èe]res)\s+recherches\b|les\s+plus\s+cit[ée]s|"
        r"most\s+cited|research\s+(?:on|into|about|in)\b|\bdoi\b|10\.\d{4,9}/|openalex|crossref|"
        r"\bth[èe]ses?\b|litt[ée]rature|studies|works\s+(?:by|of)\b|peer[- ]review|preprints?|arxiv|pubmed",
        re.I,
    ),
    "get_quote": re.compile(
        r"cours|bourse|boursi|actions?\b|cotation|cot[ée]|indices?\b|titres?\b|stocks?|shares?|prices?|prix|"
        r"valeur|vaut|bitcoin|crypto|ether|\bbtc\b|\bcac\b|\bdax\b|nikkei|ftse|sbf|compar|versus|\bvs\b|"
        r"[ée]volution|historique|history|graphique|courbe|chart|euros?\b|dollars?|livres?\b|yens?\b|francs?\b|"
        r"devises?|currenc|\b[A-Z]{3}/[A-Z]{3}\b|performance|base\s+100",
        re.I,
    ),
    "find_commune": re.compile(
        r"code\s+postal|codes\s+postaux|postcode|zip|insee|commune|population|habitants|"
        r"d[ée]partement|adresse|address|\d{5}|\d+\s*(?:bis|ter)?,?\s+(?:rue|av|bd|boulevard|"
        r"avenue|place|chemin|all[ée]e|impasse|quai|route)",
        re.I,
    ),
    "check_identifier": re.compile(r"iban|\brib\b|siren|siret|tva|\bvat\b|v[ée]rif|valid|check|contr[ôo]l", re.I),
    "route_travel": re.compile(
        r"itin[ée]raire|trajet|route|directions?|distances?|\bkm\b|kilom[èe]tres?|miles?|loin|far|temps|dur[ée]e|"
        r"how\s+long|aller|venir|rendre|rejoindre|get\s+to|go\s+to|drive|walk|cycl|bike|v[ée]lo|pied|voiture|"
        r"\bcar\b|foot|marche|marchant|rouler",
        re.I,
    ),
}
_HOWTO = re.compile(
    r"\b(?:comment|how\s+(?:do|to|can|should)|pourquoi|why|explique\w*|explain|qu'est-ce\s+qu|"
    r"c'est\s+quoi|what\s+is|what's|que\s+signifie|define|d[ée]finition)\b",
    re.I,
)
_TEXT_TASK = re.compile(r"\b(?:summari[sz]\w*|translat\w*|rewrit\w*|proofread\w*|paraphras\w*|rephras\w*|"
                        r"tradui[rst]e?|traduisez|r[ée]sume[sz]?|reformule[sz]?|corrige[sz]?|orthographe|relis|"
                        r"mets\s+en\s+forme)\b", re.I)  # fmt: skip


def _names_instrument(text: str) -> bool:
    """« Safran, ça monte ? »: a listed instrument named is the market family's own word."""
    from birds.harness.tools.opendata.markets import find_all

    return bool(find_all(text))


def veto_reason(call, text: str) -> str:
    """'' or the false-trigger family that blocks this open-data module."""
    from birds.harness import opendata_intents as O

    t = text or ""
    if call.tool == "plot_function":
        return veto_plot(t)
    if call.tool == "draw_scene":
        return veto_draw(t)
    if call.tool == "make_diagram":  # a how-to, a chart of figures, a deliverable, another tool (diagram_intents.py)
        from birds.harness.diagram_intents import veto as diagram_veto

        return diagram_veto(t)
    if call.tool == "make_qr":  # reading or scanning one, a how-to, code that makes one (qr_intents.py)
        from birds.harness.qr_intents import veto as qr_veto

        return qr_veto(t)
    if call.tool == "connect_mcp":  # a how-to about MCP, code, grammar, a cable, a document edit (connector_intents.py)
        from birds.harness.connector_intents import veto as connector_veto

        return connector_veto(t)
    if call.tool == "check_identifier":
        from birds.harness.identifier_intents import veto

        return veto(t)
    if call.tool == "groundwater_level":
        from birds.harness.groundwater_intents import veto as groundwater_veto

        return groundwater_veto(t)
    if call.tool == "station_traffic":
        from birds.harness.station_intents import veto as station_veto

        return station_veto(t)
    if call.tool == "water_quality":
        from birds.harness.water_intents import veto as water_veto

        return water_veto(t)
    if call.tool == "air_quality":  # indoor air, other pollutions, treatments, rankings, writing (air_intents.py)
        from birds.harness.air_intents import veto as air_veto

        return air_veto(t)
    if call.tool == "natural_risks":  # other risks, the news, insurance, abroad, writing (risks_intents.py)
        from birds.harness.risks_intents import veto as risks_veto

        return risks_veto(t)
    if call.tool == "energy_label":  # one dwelling, the diagnostic as a service, the law, appliances (dpe_intents.py)
        from birds.harness.dpe_intents import veto as dpe_veto

        return dpe_veto(t)
    if call.tool == "fuel_prices":  # a history or an average, a trip's cost, another energy, abroad (fuel_intents.py)
        from birds.harness.fuel_intents import veto as fuel_veto

        return fuel_veto(t)
    if call.tool == "find_school":  # holidays, rankings, catchment areas, higher education (school_intents.py)
        from birds.harness.school_intents import veto as school_veto

        return school_veto(t)
    if call.tool == "find_medicine":  # advice with no medicine named, other drugs, writing (medicine_intents.py)
        from birds.harness.medicine_intents import veto as medicine_veto

        return medicine_veto(t)
    if call.tool == "energy_now":  # the grid's mix now (energy_intents.py): colours, Bird's footprint, prices, abroad
        from birds.harness.energy_intents import veto as energy_veto

        return energy_veto(t)
    if call.tool == "find_demarche":  # writing, opinions, figures, another country (demarches_intents.py)
        from birds.harness.demarches_intents import veto as demarche_veto

        return demarche_veto(t)
    if call.tool == "find_recipe":  # takings, acceptance testing, figures of speech, writing (recipe_intents.py)
        from birds.harness.recipe_intents import veto as recipe_veto

        return recipe_veto(t)
    if call.tool == "get_brief":  # a brief to write, a debrief, a brief on a topic (brief_intents.py)
        from birds.harness.brief_intents import veto as veto_brief

        return veto_brief(t)
    if call.tool == "about_bird":  # Bird's own facts: writing about Bird, or no Bird word (about_intents.py)
        from birds.harness.about_intents import veto as veto_about

        return veto_about(t)
    if O.own_data(call.tool, t):
        return "open data false trigger (own data)"  # even when a parser fires: the card would stand in for it
    fires = any(i.tool == call.tool and i.args for i in O.detect(t))
    if _TEXT_TASK.search(t) and not (fires and call.tool == "find_commune"):
        return "open data false trigger (a task on the user's text)"  # « Translate into French: … » (not an address)
    if fires:
        return ""  # the family's own parser starts it too
    if not _CUES[call.tool].search(t) and not (call.tool == "get_quote" and _names_instrument(t)):
        return "open data: none of the family's words"
    if O._DELIVERABLE.search(t) or _TEXT_TASK.search(t) or _OWN_DATA.search(t):
        return "open data false trigger (writing or own data)"
    if call.tool == "get_quote":
        from birds.harness import finance_intents as F

        strong = F._STRONG.search(t)
        if (F._LESSON.search(t) or F._PRODUCT.search(t) or F._ACCOUNTS.search(t)) and not strong or F._OWN.search(t):
            return "market false trigger (a lesson, a product, a company's accounts or the user's own holdings)"
        if F._TASK.search(t) and not re.search(r"\b(?:cours|bourse|cotation|stock|share)", t, re.I):
            return "market false trigger (« action » as a task)"
        if F._HOWTO.search(t):
            return "open data false trigger (how-to or definition)"
        if F._IDENTITY.search(t) and not strong:  # « LVMH est une entreprise de quoi ? »: the company, not its price
            return "market false trigger (who or what a company is)"
        if F._INDEX_FACTS.search(t) and not strong:  # « la bourse de Paris ouvre à quelle heure ? »: facts, no price
            return "market false trigger (facts about an index or a market)"
        return ""
    if call.tool == "route_travel":
        if O._RT_TRANSIT.search(t):
            return "route false trigger (public transport or a flight: not a road route)"
        if re.search(r"\b(?:comment\s+(?:calculer|optimiser|choisir|r[ée]duire|organiser|planifier)|how\s+to\s+(?:plan|"
                     r"optimi[sz]e|reduce|calculate)|tourn[ée]es?|logistique|route\s+to\s+market|feuille\s+de\s+route|"
                     r"roadmap|trajectoire|parcours\s+(?:client|utilisateur|candidat|professionnel)|customer\s+journey)\b",
                     t, re.I):
            return "route false trigger (a plan, a how-to or a journey metaphor)"
        return ""
    if call.tool == "lookup_entity":
        name = str(call.args.get("name", ""))
        # the model writes a named thing as a name (« cest quoi un maine coon » → « Maine Coon »): a lowercase
        # argument is a common noun to define in words
        if not name[:1].isupper():
            return "not a proper name"
        # « c'est quoi un Maine Coon / un axolotl ? » is an encyclopedia entry (a breed, a species): the model judges
        # it against « c'est quoi un KPI / un glossaire ? » (a term to define, its training examples). This guard
        # only keeps the known false friends: « ton nom », « ce bruit », « la suite », « le problème » (the
        # conversation itself), and an acronym alone after « un » (« un KPI », « un CDI »: jargon to explain)
        asked = O.asked_thing(t)
        if asked and O.FALSE_FRIEND.match(asked):
            return "not a named thing (the conversation or the moment)"
        if re.match(r"(?i:un|une|a|an)\s+[A-Z0-9]{2,6}\s*$", asked) and name.isupper():
            return "a term to define (an acronym after « un »)"
        from birds.harness import person

        # « qui est Arthur ? »: a first name alone names nobody in particular (the parser's _proper says the same)
        if person.first_name_only(name):
            return "a first name alone (the model asks who)"
        if person.private_ask(t):  # « où habite Camille Lefébure ? »: never looked up (person.PRIVACY_NOTE)
            return "a person's private contact details"
        return ""
    if _HOWTO.search(t):
        return "open data false trigger (how-to or definition)"
    return ""


# an equation to solve or an expression to work on, with no word asking to draw it: a calculation, not a graph
_SOLVE = re.compile(r"\b(?:r[ée]sou\w*|solve\w*|calcul\w*|compute|simplifi\w*|d[ée]velopp\w*|factori\w*|expand|"
                    r"int[ée]gr\w*|primitive\w*|limite\w*|limit)\b", re.I)  # fmt: skip


def veto_plot(t: str, context: str = "") -> str:
    """The grapher's known false triggers: code or writing that draws, a how-to, an equation to solve, and any
    message with no formula in it (« fonction de la mitochondrie », figures to chart), unless it is a short
    follow-up of a request that had one (« et avec la dérivée ? », « sur [0 ; 10] plutôt »)."""
    from birds.harness import plot_intents as PI

    if PI.plot(t) is not None:
        return ""  # the grapher's own parser starts it too
    if PI._NOT.search(t):
        return "grapher false trigger (code, a how-to or writing)"
    if not PI.curves_in(t)[0] and not (len(t) <= 80 and context and PI.curves_in(context)[0]):
        return "grapher: no formula in the user's words"
    if _SOLVE.search(t) and not PI._CUE.search(t):
        return "grapher false trigger (a calculation, not a graph)"
    return ""


def veto_draw(t: str, context: str = "") -> str:
    """The drawing tool's known look-alikes (draw_intents.veto: a formula, figures, a flowchart, code, a how-to, a
    photo, a real person, a brand's logo, the figurative senses). A change to the drawing of the previous turn
    (« ajoute un soleil », « plus grand ») needs no drawing word of its own: ``context`` names draw_scene."""
    from birds.harness import draw_intents as DI

    why = DI.veto(t, context)
    if why and context and "draw_scene" in context and DI.edit(t, {"items": [], "background": "day",
                                                                     "ground": "grass"}) is not None:  # fmt: skip
        return ""
    if why:
        return why
    if not DI.CUE.search(t) and not (context and "draw_scene" in context):
        from birds.harness import draw as D

        # no drawing word: only a change to a drawing shown (« ajoute un soleil » right after one) is one
        return "" if D.edit_words(t) and context and "draw_scene" in context else "draw: no drawing word"
    return ""


def hints(text: str, history, attached: bool, lang: str) -> list:
    """The open-data parsers' calls for these words, as router hints (and the fallback when the router is off)."""
    from birds.harness import opendata_intents as O

    if attached:
        return []
    return [i for i in O.detect(text, attached, lang) if i.args]
