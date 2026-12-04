"""Hints for energy_now (birds/harness/tools/opendata/energy.py): the French electricity mix right now and the next
greener slot, asked in the user's own words. The model decides (catalogue entry ``energy_now``); this parser only
prefills the clear asks (« l'électricité est-elle verte en ce moment ? », « quand lancer ma machine ce soir ? »,
"is the grid low-carbon right now?") and names the known look-alikes:

- « vert » the colour or the party, « énergie » in the figurative sense (« plein d'énergie », an energy drink);
- Bird's own consumption (« Bird consomme combien ? »): the footprint panel's, never the grid's card;
- prices, tariffs, off-peak hours, bills, suppliers, one's own meter; power cuts and Ecowatt alerts;
- another country's grid; history and statistics (« part du nucléaire en 2023 »);
- writing, code and lessons about energy (« rédige un article sur l'énergie verte », « c'est quoi le mix ? »).

Argument: ``when`` (next | tonight | today | tomorrow) read in the words, ``next`` by default: always set, so the
call is prefilled. Pure functions, no I/O."""

from __future__ import annotations

import re

from birds.harness.intents import Intent

# the grid itself: electricity, the power mix, the network, RTE's data
GRID = re.compile(
    r"\b(?:l'|de\s+l'|d')?[ée]lectricit[ée]\b|\bmix\s+(?:[ée]lectrique|[ée]nerg[ée]tique)\b|"
    r"\br[ée]seau\s+[ée]lectrique\b|\bcourant\s+[ée]lectrique\b|\bproduction\s+[ée]lectrique\b|"
    r"\b[ée]co2mix\b|\brte\b|\bheures?\s+vertes?\b|\bcr[ée]neaux?\s+(?:plus\s+)?verts?\b|"
    r"\belectricity\b|\b(?:power|electric(?:ity)?)\s+(?:grid|mix|supply)\b|\bthe\s+grid\b|\bgrid\b|\bfrench\s+power\b",
    re.I,
)
# green, decarbonised, carbon: what the person wants to know about it
GREEN = re.compile(
    r"\bverte?s?\b|\bd[ée]carbon\w*|\bbas\s+carbone\b|\bcarbon[ée]e?s?\b|\bcarbone\b|\bco2\b|\bco₂\b|\bpropres?\b|"
    r"\brenouvelables?\b|\bfossiles?\b|\bpollu\w*|\b[ée]missions?\b|\bintensit[ée]\b|"
    r"\bgreen(?:er|est)?\b|\blow[- ]carbon\b|\bclean(?:er|est)?\b|\brenewables?\b|\bcarbon\b|\bdirty\b|\bfossil\b",
    re.I,
)
# now, tonight, today, tomorrow: the ask is about the coming hours, not a lesson
NOW = re.compile(
    r"\b(?:en\s+ce\s+moment|maintenant|actuellement|l[àa]\s+tout\s+de\s+suite|aujourd'hui|ce\s+soir|cette\s+nuit|"
    r"cet\s+apr[èe]s-midi|ce\s+matin|demain|tout\s+[àa]\s+l'heure|tant[ôo]t|à\s+quelle\s+heure|quand|"
    r"right\s+now|now|currently|at\s+the\s+moment|today|tonight|overnight|this\s+(?:afternoon|evening|morning)|"
    r"tomorrow|when|what\s+time)\b",
    re.I,
)
# a heavy use to place in time: the washing machine, the dishwasher, charging the car, a long computation
HEAVY = re.compile(
    r"\b(?:(?:ma|la|une|mon|le|my|the)\s+)?(?:machine(?:\s+[àa]\s+laver)?|lave-?(?:linge|vaisselle)|s[èe]che-?linge|"
    r"lessive|four\s+(?:industriel|[ée]lectrique)|pompe\s+[àa]\s+chaleur|recharge[rz]?\s+(?:ma|la|mon|le)\s+(?:voiture|v[ée]hicule|batterie|trottinette|v[ée]lo)|"
    r"recharge\s+de\s+(?:ma|la)\s+(?:voiture|batterie)|chauffe-?eau|ballon\s+d'eau\s+chaude|"
    r"(?:mon|mes|le|les)\s+(?:calculs?|entra[îi]nements?|rendus?|traitements?\s+lourds?)|"
    r"washing\s+machine|dishwasher|tumble\s+dryer|dryer|laundry|charge\s+(?:my|the)\s+(?:car|ev|electric\s+car)|"
    r"(?:my|the)\s+(?:computation|training\s+run|render|batch\s+job))\b",
    re.I,
)
TIMING = re.compile(
    r"\b(?:quand|[àa]\s+quelle\s+heure|quel(?:le)?\s+(?:est\s+le\s+)?(?:meilleur\s+)?(?:moment|heure|cr[ée]neau)|"
    r"meilleur\s+(?:moment|cr[ée]neau)|plut[ôo]t\s+(?:maintenant|ce\s+soir|cette\s+nuit)|"
    r"when\s+(?:should|to|can|is)|what\s+time|best\s+time|good\s+time)\b",
    re.I,
)
# not the grid's mix right now: colours and parties, the figurative energy, Bird's own footprint, prices and
# tariffs, one's own meter, power cuts, history and statistics
NOT = re.compile(
    r"\b(?:couleur|feu\s+vert|vert\s+(?:pomme|bouteille|sapin|d'eau|olive|kaki|fonc[ée]|clair)|espaces?\s+verts?|"
    r"th[ée]\s+vert|les\s+verts|europe\s+[ée]cologie|haricots?\s+verts?|carte\s+verte|"
    r"pleine?s?\s+d'[ée]nergie|panneaux?\s+solaires?|photovolta\w*|manque\s+d'[ée]nergie|boisson\s+[ée]nergisante|energy\s+drink|"
    r"bird\s+(?:consomme|utilise|tourne)|(?:tu|vous)\s+consomm\w*|ta\s+consommation|votre\s+consommation|"
    r"empreinte|footprint|your\s+(?:energy|power|consumption)|you\s+(?:use|consume)|consommation\s+(?:de\s+l'|d'une\s+)?ia|"
    r"(?:chatgpt|une\s+ia|l'ia|an?\s+ai|the\s+ai)\s+(?:consomme|uses?|consumes?)|"
    r"prix|tarifs?|heures?\s+(?:creuses|pleines)|facture|abonnement|fournisseur|kwh\s+co[uû]te|co[uû]t|"
    r"tempo|ejp|price|bill|tariff|off[- ]peak|supplier|"
    r"(?:mon|ma|mes|my)\s+(?:compteur|linky|consommation|panneaux|installation)|linky|"
    r"coupures?|d[ée]lestage|panne|blackout|power\s+cut|outage|ecowatt|"
    r"historique|[ée]volution|depuis\s+(?:19|20)\d\d|en\s+(?:19|20)\d\d|in\s+(?:19|20)\d\d|l'ann[ée]e\s+derni[èe]re|"
    r"last\s+year|history|trend|par\s+an|annuel\w*|per\s+year)\b",
    re.I,
)
# Bird's own consumption, or an AI's: the footprint panel answers (« Bird consomme combien ? »), never the grid card
# the consumer is the subject, right before its verb (« Bird consomme », "do you really use"): never « l'électricité
# que je consomme » nor "the grid uses", the person's own use and the grid's mix
SELF = re.compile(
    r"\b(?:bird|chatgpt|claude|mistral|une\s+ia|l'ia|ia|ai|you|tu)\s+(?:\w+\s+)?(?:consomm\w*|uses?|consumes?)\b|"
    r"\bconsomm\w*[^.?!]{0,40}\b(?:bird|chatgpt|ia|ai|une\s+requ[êe]te|une\s+question|un\s+prompt)\b|"
    r"\b(?:how\s+much|combien)\b[^.?!]{0,40}\b(?:bird|you|tu|une\s+ia|an?\s+ai|requ[êe]te|query|prompt)\b",
    re.I,
)
# writing, code, a lesson or a definition: energy is a subject there, never a card
WRITING = re.compile(
    r"\b(?:r[ée]dig\w*|[ée]cri(?:s|re|vez|t)\b|article|expos[ée]|dissertation|mail|e-mail|courriel|lettre|post|"
    r"tradui\w*|translat\w*|draft|write|essay|pr[ée]sentation|diapo\w*|slides?|"
    r"quiz|cours\s+sur|le[çc]on|exercice|po[èe]me|slogan|greenwashing)\b",
    re.I,
)
# code and summaries: a subject only without a time cue (« quand lancer mon script ce soir ? » is the card's ask, as
# « résume-moi le mix électrique actuel »)
CODE = re.compile(r"\b(?:script|python|code|fonction|function|r[ée]sum\w*|summari[sz]\w*)\b", re.I)
CURRENT = re.compile(r"\bactuel(?:le)?s?\b|\blatest\b|\bcurrent\b", re.I)
HOWTO = re.compile(
    r"\b(?:comment\s+(?:fonctionne|marche|est\s+produite?|produit-on|calcule)|pourquoi|explique\w*|c'est\s+quoi|"
    r"qu'est-ce\s+qu|d[ée]finition|d[ée]finis|how\s+(?:does|is|do)|why|explain|what\s+is|what's)\b",
    re.I,
)
# the words of the family, wider than the cues: a call the model proposes with none of them is refused
VOCAB = re.compile(
    r"[ée]lectri|[ée]nergi|energy|power|grid|r[ée]seau|courant|co2|co₂|carbon|vert|green|propre|clean|renouvel|"
    r"renewab|nucl[ée]|solaire|solar|[ée]olien|wind|machine|lave|laundry|lessive|linge|four\b|dishwasher|dryer|recharg|charg|calcul|"
    r"comput|heure\s+verte|[ée]co2mix|\brte\b|fossil",
    re.I,
)
# a timing ask about the wash itself, not the grid: dry by the morning, the programme, the temperature
NOT_TIMING = re.compile(r"\b(?:sec|s[èe]che(?!-?linge)|pr[êe]te?|programmes?|temp[ée]rature|degr[ée]s|dure|"
                        r"combien\s+de\s+temps|how\s+long|dry\s+by|ready\s+by)\b|°", re.I)  # fmt: skip
# the energy words a call needs at least one of, besides the grid and a heavy use (« mets le titre en vert »: none)
ENERGY_WORD = re.compile(r"[ée]nergi|energy|power|co2|co₂|carbon|nucl[ée]a|renouvel|renewab|solaire|solar|[ée]olien|"
                         r"\bwind\b|fossil|gaz\b|\bgas\b|r[ée]seau|\bgrid\b|[ée]met|[ée]mission", re.I)  # fmt: skip
MIX = re.compile(r"\b(?:mix\s+(?:[ée]lectrique|[ée]nerg[ée]tique)|(?:power|electricity|energy)\s+mix|[ée]co2mix|"
                 r"heures?\s+vertes?|cr[ée]neaux?\s+(?:plus\s+)?verts?)\b", re.I)  # fmt: skip
_PREP_PLACE = re.compile(r"\b(?:en|au|aux|in|for|of)\s+(?:the\s+)?([A-ZÀ-Ý][\w'À-ÿ-]+(?:\s+[A-ZÀ-Ý][\w'À-ÿ-]+)?)")


def abroad(text: str) -> bool:
    """Another country's grid is named (« en Allemagne », "in the UK"): the card covers mainland France only."""
    from birds.harness.tools.opendata import countries

    for m in _PREP_PLACE.finditer(text or ""):
        got = countries.find(m.group(1))
        if got and "FR" not in got:
            return True
    return bool(re.search(r"\b(?:uk|u\.s\.|usa|us)\s+grid\b|\bcaliforni\w*|\btexas\b|\b[ée]tats-unis\b", text or "",
                          re.I))  # fmt: skip


def when_of(text: str) -> str:
    t = text or ""
    if re.search(r"\b(?:ce\s+soir|cette\s+nuit|cette\s+soir[ée]e|tonight|overnight|this\s+evening|la\s+nuit)\b", t, re.I):
        return "tonight"
    if re.search(r"\b(?:demain|tomorrow)\b", t, re.I):
        return "tomorrow"
    if re.search(r"\b(?:aujourd'hui|cet\s+apr[èe]s-midi|d'ici\s+ce\s+soir|dans\s+la\s+journ[ée]e|today|this\s+"
                 r"afternoon|later\s+today)\b", t, re.I):  # fmt: skip
        return "today"
    return "next"


def asked(text: str) -> bool:
    """The words ask for the grid's mix now or a greener time for a heavy use (the bench's « started »)."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not t or len(t) > 220 or NOT.search(t) or SELF.search(t) or WRITING.search(t) or CODE.search(t) or abroad(t):
        return False
    if HOWTO.search(t) and not NOW.search(t):
        return False
    grid_green = bool(MIX.search(t) or (GRID.search(t) and GREEN.search(t)))
    if grid_green and (NOW.search(t) or re.search(r"\?\s*$", t) or MIX.search(t)):
        return True
    # « quand lancer ma machine ce soir ? », "best time to run my dishwasher tonight": a heavy use to place in time
    return bool(TIMING.search(t) and HEAVY.search(t) and (GREEN.search(t) or GRID.search(t) or NOW.search(t))
                and not NOT_TIMING.search(t))


def energy(text: str, lang: str = "fr") -> Intent | None:
    t = " ".join(str(text or "").replace("’", "'").split())
    if not asked(t):
        return None
    return Intent("energy_now", {"when": when_of(t)}, keep_web=False, mode="energy")


def veto(text: str) -> str:
    """'' or the false-trigger family that blocks an energy_now call the model proposed."""
    t = " ".join(str(text or "").replace("’", "'").split())
    if not VOCAB.search(t):
        return "energy: none of the family's words"
    if not (GRID.search(t) or MIX.search(t) or HEAVY.search(t) or ENERGY_WORD.search(t)):
        return "energy: none of the grid's words (« vert » alone is a colour)"
    if HEAVY.search(t) and NOT_TIMING.search(t) and not (GRID.search(t) or GREEN.search(t)):
        return "energy false trigger (the wash itself: dry by, programme, temperature)"
    if SELF.search(t):
        return "energy false trigger (Bird's own consumption: the footprint panel)"
    if NOT.search(t):
        return "energy false trigger (a colour, Bird's own footprint, a price or tariff, a power cut, history)"
    if WRITING.search(t):
        return "energy false trigger (writing, code or a lesson)"
    if CODE.search(t) and not (NOW.search(t) or TIMING.search(t) or CURRENT.search(t)):
        return "energy false trigger (code or a summary about energy, no time asked)"
    if abroad(t):
        return "energy false trigger (another country's grid: the card covers mainland France)"
    if HOWTO.search(t) and not NOW.search(t):
        return "energy false trigger (a definition or an explanation, not the mix now)"
    return ""
