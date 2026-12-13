"""Deterministic reading of the user's OWN words: does this request ask for places, a company or a conversion?

Bird S 4B was never trained on find_places / find_company / convert_currency. So the harness does the work: when
a parser below is confident it returns the tool call itself (``Intent.args``), which the agent runs before the
first generation ("prefill", tagged "automatic" in the UI); when it only sees a hint it returns ``args=None`` and
the tool is merely offered. Pure functions, no I/O: see tests/test_intents.py.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass
class Intent:
    tool: str  # "find_places" | "find_company" | "convert_currency"
    args: dict | None  # None: offer the tool, do not call it
    keep_web: bool = True  # False: web_search / read_page withdrawn for this turn
    mode: str = ""  # places: near | route | where | list | address


# ---------------------------------------------------------------- normalisation

_POLITE = re.compile(r"\b(?:s'il te pla[iî]t|s'il vous pla[iî]t|stp|svp|please|merci)\b", re.I)
_LEAD = re.compile(
    r"^(?:(?:bonjour|bonsoir|salut|hello|hi)\b[\s,!]*|"
    # « pourriez-vous m'indiquer où… », « est-ce que tu peux me dire où… », « dis-moi où… », « je voudrais l'adresse… »
    r"(?:est-ce que |pourrais-tu |peux-tu |pouvez-vous |pourriez-vous |tu peux |tu sais |sais-tu |savez-vous |"
    r"can you |could you )?(?:tu peux |pourrais-tu |peux-tu |pourriez-vous )?(?:me dire |m'indiquer |me donner )|"
    r"dis-moi |je voudrais (?:savoir |conna[iî]tre )?|j'aimerais (?:savoir |conna[iî]tre )?|"
    # spoken or typed fast: « euh trouve-moi… », « bon montre-moi où… », « je veux savoir où… », « c koi l'adresse… »
    r"(?:euh|bon|alors|ok donc|donc)\b[\s,]+|je veux (?:savoir |conna[iî]tre )|tu sais |sais-tu |"
    r"il me faudrait |c'?\s?est quoi |c (?:quoi|koi) |"
    r"(?:est-ce que |pourrais-tu |peux-tu |pouvez-vous |tu peux |can you |could you )?"
    r"(?:montre(?:-moi)?|affiche(?:-moi)?|donne(?:-moi)?|trouve(?:-moi)?|cherche(?:-moi)?|indique(?:-moi)?|"
    r"liste(?:-moi)?|propose(?:-moi)?|conseille(?:-moi)?|recommande(?:-moi)?|je cherche|"
    r"show(?: me)?|find(?: me)?|give me|tell me|list|recommend|suggest)\b[\s,:]*)",
    re.I,
)


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").replace("’", "'")
    t = _POLITE.sub(" ", t)
    t = " ".join(t.split()).strip(" ?!.,;:")
    for _ in range(3):
        t = _LEAD.sub("", t).strip(" ?!.,;:")
    return t


# ---------------------------------------------------------------- places

# surface form (regex) -> Nominatim keyword
KINDS: list[tuple[str, str]] = [
    (r"restaurants?|restos?", "restaurant"),
    (r"caf[ée]s?|coffee shops?", "cafe"),
    (r"bars?|pubs?", "bar"),
    (r"h[ôo]tels?", "hotel"),
    (r"pharmacies?|pharmacy|pharamcies?", "pharmacy"),
    (r"parkings?|car parks?", "parking"),
    (r"banques?|banks?", "bank"),
    (r"distributeurs?(?: de billets)?|dab|atms?|cash machines?", "atm"),
    (r"supermarch[ée]s?|supermarkets?", "supermarket"),
    (r"stations?[- ]service|gas stations?|petrol stations?", "fuel"),
    (r"garages?(?: auto(?:mobiles?)?)?|m[ée]caniciens?|car repairs?|garagistes?", "car_repair"),
    (r"boulangeries?|bakery|bakeries", "bakery"),
    (r"bornes? de recharge|charging stations?", "charging station"),
    (r"coworkings?|espaces? de coworking", "coworking"),
    (r"salles? de r[ée]union|meeting rooms?", "conference centre"),
    (r"bureaux? de poste|postes?|post offices?", "post office"),
    (r"gares?|train stations?", "train station"),
    (r"stations? de m[ée]tro|m[ée]tros?|subway stations?", "subway station"),
    (r"h[ôo]pitaux|h[ôo]pital|hospitals?", "hospital"),
    (r"m[ée]decins?|doctors?", "doctors"),
    (r"imprimeries?|copy ?shops?|print shops?", "copyshop"),
    (r"librairies?|bookshops?|bookstores?", "bookshop"),
    (r"mus[ée]es?|museums?", "museum"),
    (r"cin[ée]mas?|cinemas?", "cinema"),
    (r"salles? de sport|gyms?", "fitness centre"),
    (r"cr[èe]ches?|nurseries", "kindergarten"),
    (r"[ée]coles?|schools?", "school"),
    (r"brasseries?", "restaurant"),
    (r"pizzerias?|pizza (?:places?|shops?|joints?|restaurants?)", "pizza"),  # EN parity: « a pizza place »
    (r"fleuristes?|florists?", "florist"),
    (r"laveries?|laundrettes?", "laundry"),
]
_KIND = "(?P<kind>" + "|".join(f"(?:{k})" for k, _ in KINDS) + ")"
_NAME = r"(?P<{}>[^?!\n]{{2,80}})"

_NEAR_WORDS = (
    r"(?:près\s+d(?:e\s+|u\s+|es\s+|')|pres\s+d(?:e\s+|u\s+|es\s+|')|à\s+côté\s+d(?:e\s+|u\s+|es\s+|')|"
    r"a\s+cote\s+d(?:e\s+|u\s+|')|autour\s+d(?:e\s+|u\s+|es\s+|')|proches?\s+d(?:e\s+|u\s+|es\s+|')|"
    r"aux\s+alentours\s+d(?:e\s+|u\s+|es\s+|')|dans\s+le\s+quartier\s+d(?:e\s+|u\s+|es\s+|')|vers\s+|"
    r"near\s+|around\s+|close\s+to\s+|next\s+to\s+|by\s+|"
    # « un resto pas loin de la gare », « hotel proche gare part dieu » (typed without « de »)
    r"pas\s+(?:trop\s+)?loin\s+d(?:e\s+|u\s+|es\s+|')|proches?\s+(?=[^\W\d_])|"
    r"[àa]\s+proximit[ée]\s+d(?:e\s+|u\s+|es\s+|')|"
    # « une pharmacie à Nantes », « un garage dans Versailles »: a kind in a town (letters after it, never « à 100 € »)
    r"(?:à|a|dans|sur|in)\s+(?=[^\W\d_]))"
)
_ART = r"(?:la\s+|le\s+|l'|les\s+|the\s+)?"
_RX_NEAR = re.compile(
    r"(?:^|\b)(?:des\s+|les\s+|un\s+|une\s+|quelques\s+|bons?\s+|meilleurs?\s+|good\s+|some\s+|a\s+|the\s+)?"
    + _KIND
    + r"(?:\s+[\w-]+){0,4}?\s+"  # « hôtels y a-t-il autour de… »
    + _NEAR_WORDS
    + _ART
    + _NAME.format("near"),
    re.I,
)
_RX_NEAREST = re.compile(
    r"(?:\b(?:the\s+)?(?P<nr>nearest|closest)\s+|\b(?:la\s+|le\s+|l')?)"
    + _KIND
    + r"(?(nr)\s+(?:to|from)\s+|\s+(?:la|le)\s+plus\s+proche\s+(?:de\s+(?:la\s+|l')?|du\s+|des\s+|d'))"
    + _ART
    + _NAME.format("near"),
    re.I,
)
_HOW_GO = (  # « comment aller », « comment venir », « comment on va », « comment je fais pour aller »
    r"comment\s+(?:aller|se\s+rendre|venir|y\s+aller|s'y\s+rendre|on\s+va|je\s+vais|"
    r"(?:je\s+fais|on\s+fait|faire)\s+pour\s+(?:aller|venir|se\s+rendre|me\s+rendre))"
)
_RX_ROUTE = re.compile(
    r"(?:itin[ée]raire|trajet|" + _HOW_GO + r"|directions?|route|how\s+(?:do\s+i\s+|to\s+)?get)"
    r"\s+(?:de\s+|du\s+|depuis\s+|from\s+)" + _ART + r"(?P<a>[^?!\n]{2,80}?)\s+(?:à\s+|a\s+|au\s+|jusqu'à\s+|"
    r"jusqu'au\s+|vers\s+|to\s+)" + _ART + _NAME.format("b"),
    re.I,
)
_RX_ROUTE1 = re.compile(
    r"(?:itin[ée]raire|trajet|" + _HOW_GO + r"|directions?|how\s+(?:do\s+i\s+|to\s+)?get)"
    r"\s+(?:à\s+|a\s+|au\s+|aux\s+|vers\s+|jusqu'à\s+|jusqu'au\s+|pour\s+(?:aller\s+(?:à\s+|a\s+|au\s+))?|to\s+)"
    + _ART
    + _NAME.format("b"),
    re.I,
)
_RX_WHERE = re.compile(
    # typed fast on a phone: « ou es la boutique… », « c est ou le siège… », « ou ce trouve… », « adrese de… »
    # (never « où en est le projet »)
    r"^(?:o[uù]\s+(?:(?:se|ce|ça\s+se|ca\s+se|sa\s+se)\s+(?:trouve(?:nt)?|situe(?:nt)?)|est|es|ets|sont|son)"
    r"(?:\s+situ[ée]e?s?)?(?:\s+exactement)?|"
    r"(?:c'?\s?est|c)\s+o[uù](?:\s+(?:exactement|donc|d[ée]j[àa]))?|(?:what'?s|what\s+is)\s+the\s+address\s+of|"
    r"(?:quelle\s+est\s+)?l?'?adr?e?ss?e(?:\s+(?:exacte|pr[ée]cise|postale|compl[èe]te))?\s+(?:de\s+|du\s+|des\s+|d')|"
    r"localise(?:-moi)?|(?:une\s+|la\s+)?carte\s+(?:de\s+|du\s+|des\s+|d')|"
    r"(?:un\s+|le\s+)?plan\s+(?:d'acc[èe]s|de\s+situation)\s+(?:de\s+|du\s+|d'|des\s+|au\s+|aux\s+|à\s+|a\s+|pour\s+)?|"
    r"acc[èe]s\s+(?:au|aux|à|a)|"
    r"where(?:\s+is|'s|\s+are)|(?:the\s+)?address\s+of|(?:a\s+)?map\s+of|locate)(?:\s+|(?<=[\s']))"
    + _ART
    + r"(?:(?:ville|city)\s+(?:de\s+|d'|of\s+))?"
    + _NAME.format("q"),
    re.I,
)
_RX_SITUE_MAP = re.compile(  # « situe Nantes sur une carte », « (montre-moi) la tour Eiffel sur une carte »
    r"^(?:situe(?:-moi)?\s+" + _ART + r"(?P<q>[^?!\n]{2,80}?)|(?:la\s+|le\s+|l'|the\s+)?"
    r"(?P<q2>[^\W\d_][\w'-]+(?:\s+[^\W\d_][\w'-]+){0,3}))"
    r"\s+(?:sur\s+(?:une|la)\s+carte|on\s+(?:a|the)\s+map)\b"
    # « sur une carte, la gare de Lyon »
    r"|^(?:sur\s+(?:une|la)\s+carte|on\s+a\s+map)\s*[,:]?\s+" + _ART + r"(?P<q3>[^?!\n]{2,80})$",
    re.I,
)
# an explicit map ask: any target is a place (« carte de la bretagne »)
_MAP_ASK = re.compile(
    r"^(?:(?:une\s+)?carte\b|(?:a\s+)?map\b|localise|locate|situe)|\bsur\s+(?:une|la)\s+carte\b", re.I
)
# « les parkings de aix »: a plural kind of place in a town, said bare
_RX_KIND_OF = re.compile(
    r"^(?:les\s+|des\s+)?" + _KIND + r"\s+(?:de\s+|du\s+|d')(?P<near>[^\W\d_][\w' -]{1,40})$", re.I
)
_NOT_TOWN = re.compile(  # « les écoles de commerce », « les pharmacies de garde »: a complement, not a town
    r"^(?:garde|commerce|nuit|jour|luxe|sport|langues?|musique|danse|conduite|cuisine|ing[ée]nieurs?|management|"
    r"art|design|formation|quartier|proximit[ée]|ville|campagne|montagne|mer|charme|r[ée]f[ée]rence|qualit[ée]|"
    r"l'entreprise|entreprise|soir|week-end)\b",
    re.I,
)
# « itinéraire Lyon Grenoble », « trajet paris marseille »
_RX_ROUTE_BARE = re.compile(
    r"^(?:itin[ée]raire|trajet)\s+(?P<a>[^\W\d_][\w'-]+)\s+(?:(?:->|[-–>→])\s*)?(?P<b>[^\W\d_][\w'-]+)$", re.I
)
_NOT_STOP = re.compile(
    r"^(?:domicile|travail|boulot|maison|retour|aller|quotidien|formation|professionnel|carri[èe]re|"
    r"le|la|les|de|du|des|pour|en|vers|optimal|rapide|direct|habituel)$",
    re.I,
)
_ARTICLE_BEFORE = re.compile(r"(?:\b(?:la|le|les|the|un|une|des)\s+|l')$", re.I)
_TOWNISH = re.compile(r"[^\W\d_][\w'-]+(?:\s+(?:en|sur)\s+[^\W\d_][\w'-]+|\s+[^\W\d_][\w'-]+)?")
_APPS = re.compile(  # office software and tools: « où est Teams ? » asks for a menu, not a map
    r"(?i:excel|word|outlook|teams|powerpoint|power point|sharepoint|onedrive|one drive|drive|google drive|slack|"
    r"intranet|extranet|notion|jira|confluence|zoom|gmail|sap|salesforce|trello|asana|dropbox|onenote|"
    r"windows|chrome|firefox|safari|edge|acrobat|photoshop|canva|figma|github|gitlab)"
)
_Q2_NOT_PLACE = re.compile(
    r"\b(?:mets?|mettre|ajoute\w*|place[rz]?|positionne\w*|affiche\w*|montre\w*|pointe\w*|marque\w*|"
    r"ça|ca|cela|ce|cet|cette|ces|les|le|la|tout|tous|put|add|show|this|that|these|them|it)\b",
    re.I,
)
_NOT_TARGET = re.compile(  # « c'est où que je change… », « où est passée ma commande », « c'est où demain ? »
    r"^(?:que\b|qu'|pass[ée]e?s?\b|demain\b|aujourd'hui\b|hier\b|maintenant\b|ce soir\b|tomorrow\b|today\b|now\b|"
    r"ensuite\b|apr[èe]s\b|maman\b|papa\b|mamie\b|papi\b|papy\b|mom\b|mum\b|dad\b)",
    re.I,
)
_POSSESSIVE = re.compile(
    r"^(?:mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leurs?|my|your|our|his|her|their)(?=\s|$)", re.I
)
_LIST_NOUNS = (
    r"(?:sites|adresses|lieux|agences|bureaux|magasins|boutiques|villes|implantations|entrepôts|entrepots|"
    r"locations|offices|stores|places|cities|sites)"
)
_RX_LIST = re.compile(
    r"(?:compare|situe|place|localise|carte|map|mets\s+sur\s+(?:une|la)\s+carte|show\s+on\s+a\s+map)\s+"
    r"(?:ces\s+|les\s+|nos\s+|these\s+|our\s+)?(?:\d+\s+|deux\s+|trois\s+|quatre\s+|cinq\s+|two\s+|three\s+|"
    r"four\s+|five\s+)?" + _LIST_NOUNS + r"(?:\s+[^:\n]{0,60})?\s*:\s*(?P<list>.+)",
    re.I,
)
_PLACE_WORD = re.compile(
    r"\b(?:adresse|carte|plan|map|où|ou se|itin[ée]raire|trajet|localise|situe|aller|venir|accès|acces|address|"
    r"where|directions?)\b",
    re.I,
)
_HINT = re.compile(  # never the bare word "plan": "fais-moi un plan pour la présentation" is an outline
    r"\b(?:carte|plan d'accès|plan de situation|map|itin[ée]raire|adresse|lieux?|o[uù] (?:se trouve|est)|près d|"
    r"à côté d|near|nearby|where)\b",
    re.I,
)
_NEVER = re.compile(
    r"\b(?:fichiers?|dossiers?|documents?|boutons?|menus?|onglets?|r[ée]glages?|param[èe]tres?|options?|projets?|tickets?|bugs?|"
    r"erreurs?|code|fonction|variable|cellule|colonne|e-?mails?|mail|courriel|adresse (?:ip|mac|e-?mail|mail|url|web)|"
    r"urls?|liens?|site web|website|pages?|slides?|diapos?|en est|on en est|files?|folders?|buttons?|settings?|projects?|"
    r"spreadsheet|ip address|email address|vpn|wi-?fi|venir [àa] bout|"
    r"carte (?:graphique|de visite|bancaire|bleue|cadeau|son|m[èe]re|sim|vitale|grise|de fidélité|mentale|heuristique)|"
    r"mind ?map|"
    r"plan (?:d'action|de formation|de charge|comptable|marketing|projet|de financement|social|de table|"
    r"de travail|de communication|de continuit[ée])|business plan|action plan|graphics card|credit card)\b",
    re.I,
)
# the OBJECT of "où est / adresse de / where is" is a document, a meeting or an office notion: never a place ask
_DOC_TARGET = re.compile(
    r"\b(?:contrats?|rapports?|reports?|dossiers?|fichiers?|files?|documents?|docs?|mails?|e-?mails?|courriels?|"
    r"r[ée]unions?|meetings?|factur\w*|invoices?|billing|devis|notes?|comptes?[- ]rendus?|cr|compta\w*|"
    r"pr[ée]sentations?|slides?|diapos?|tableurs?|budgets?|pi[èe]ces? jointes?|attachments?|pdf|contexte|essentiel|"
    r"points?|ordres? du jour|agenda|planning|proc[ée]dures?|process|mentionn\w*|ce contrat|ce document|summary|"
    r"synth[èe]se|minutes|deck|draft|brouillon|q[1-4]|diff[ée]rences?|int[ée]r[êe]ts?|probl[èe]mes?|soucis?|"
    r"avantages?|inconv[ée]nients?|logique|valeur|value|deal|catch|difference|problem|issue|point mort|solutions?|"
    r"donn[ée]es|data|crm|erp|logiciels?|applications?|applis?|outils?|plateformes?|portail|base de donn[ée]es)\b",
    re.I,
)
# a person: civility, colleague, a home, or a common first name followed by a surname (never geocoded)
_PERSON_WORDS = re.compile(
    r"(?:\b(?:Mme|Mlle|Monsieur|Madame|Mademoiselle|Mrs|Ms|Mr|Dr)\b\.?|\bM\.\s|"
    r"\b(?:mon|ma|mes|notre|nos|my|our)\s+(?:coll[èe]gues?|colleagues?|coworkers?|manager|cheff?e?|boss|"
    r"stagiaires?|employ[ée]e?s?|salari[ée]e?s?|assistante?)\b|\b(?:habite\w*|domicile|vit|vivent|lives?|living|"
    r"home address|adresse (?:perso\w*|priv[ée]e|du domicile))\b)",
    re.I,
)
FIRST_NAMES = frozenset(
    """jean pierre paul jacques michel philippe alain nicolas thomas julien antoine louis lucas hugo léo leo arthur
    gabriel raphaël raphael jules adam nathan théo theo maxime alexandre olivier christophe laurent stéphane stephane
    sébastien sebastien vincent françois francois patrick david eric éric frédéric frederic marc bruno didier
    guillaume romain mathieu matthieu benoît benoit damien pascal thierry yves henri marie anne sophie julie camille
    claire isabelle nathalie sandrine céline celine catherine christine sylvie valérie valerie laura léa lea emma
    chloé chloe manon sarah inès ines alice louise jade lina zoé zoe juliette pauline caroline aurélie aurelie émilie
    emilie hélène helene charlotte mathilde lucie agnès agnes martine françoise francoise monique nicole brigitte
    john james robert michael william richard joseph charles mary patricia jennifer linda elizabeth susan jessica
    karen emily anna peter mark steven kevin brian george edward daniel matthew andrew joshua chris tom tim mike
    """.split()
)
_LANDMARK = re.compile(
    r"\b(?:tour|gare|mairie|h[ôo]tel de ville|pr[ée]fecture|place|rue|avenue|av|boulevard|bd|quai|pont|parc|jardin|"
    r"square|mus[ée]e|ch[âa]teau|cath[ée]drale|basilique|[ée]glise|abbaye|palais|op[ée]ra|th[ée][âa]tre|stade|"
    r"a[ée]roport|port|plage|lac|mont|col|for[êe]t|universit[ée]|campus|lyc[ée]e|coll[èe]ge|h[ôo]pital|clinique|"
    r"si[èe]ge|zone|quartier|centre|ville|village|r[ée]gion|d[ée]partement|arc|cit[ée]|march[ée]|halles?|"
    r"tower|station|airport|museum|park|bridge|street|road|cathedral|castle|palace|city|town|beach|lake|"
    r"mountain|island|[îi]le|monument|memorial|stadium|university|headquarters|hq|campus)\b",
    re.I,
)


# Towns, regions and countries a user may type in lowercase (« ou est nantes », « trajet paris marseille ») or that
# name a place, not a company or a team (« combien de salariés à Paris »). Accents and case are ignored.
KNOWN_PLACES = frozenset(
    """paris marseille lyon toulouse nice nantes montpellier strasbourg bordeaux lille rennes reims toulon
    saint-etienne le-havre grenoble dijon angers nimes villeurbanne clermont-ferrand le-mans aix aix-en-provence brest
    tours amiens limoges annecy perpignan boulogne-billancourt metz besancon orleans rouen mulhouse caen nancy
    argenteuil montreuil saint-denis roubaix tourcoing avignon poitiers versailles nanterre creteil pau la-rochelle
    calais cannes antibes colmar bourges vierzon chartres lens arras dunkerque valence ajaccio bastia bayonne biarritz
    lorient vannes quimper saint-malo cherbourg niort angouleme troyes chambery blois laval beauvais evry cergy massy
    orly roissy toussus-le-noble saclay vincennes neuilly levallois issy courbevoie puteaux saint-cloud meudon rueil
    vichy valenciennes douai cholet saint-nazaire montauban albi rodez carcassonne beziers sete narbonne frejus hyeres
    gap auxerre nevers macon belfort epinal thionville charleville sedan compiegne soissons evreux lisieux alencon
    aurillac tarbes lourdes agen perigueux brive tulle gueret moulins chateauroux deauville honfleur chamonix lens
    bretagne normandie alsace lorraine provence corse bourgogne auvergne aquitaine occitanie champagne picardie savoie
    vendee ile-de-france idf paca hauts-de-france grand-est nouvelle-aquitaine pays-de-la-loire centre-val-de-loire
    auvergne-rhone-alpes bourgogne-franche-comte cote-d'azur landes dordogne gironde finistere morbihan jura vosges
    ardeche drome isere vaucluse herault haute-savoie
    france belgique suisse allemagne espagne italie portugal royaume-uni angleterre ecosse irlande pays-bas hollande
    luxembourg autriche pologne grece suede norvege danemark finlande maroc algerie tunisie senegal canada quebec usa
    etats-unis mexique bresil argentine chine japon inde australie russie turquie egypte europe afrique asie
    london londres new-york berlin madrid barcelone barcelona rome milan turin venise florence naples lisbonne lisbon
    porto bruxelles brussels anvers gand liege geneve geneva lausanne zurich berne bale amsterdam rotterdam la-haye
    munich francfort frankfurt hambourg cologne vienne prague varsovie budapest athenes dublin edimbourg manchester
    stockholm oslo copenhague helsinki montreal toronto vancouver tokyo pekin shanghai hong-kong singapour dubai
    casablanca rabat marrakech tunis alger dakar abidjan istanbul moscou los-angeles san-francisco chicago boston
    washington miami sydney melbourne monaco
    """.split()
)
_ARTICLE_LEAD = re.compile(r"^(?:la|le|les|l'|the)\s*", re.I)


def _fold(text: str) -> str:
    """'Île-de-France' -> 'ile-de-france', 'côte d'Azur' -> 'cote-d'azur': lowercase, no accents, hyphens for spaces."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower().replace("’", "'")
    return re.sub(r"\s+", "-", _ARTICLE_LEAD.sub("", t.strip(" .,;:!?")))


def known_place(q: str) -> bool:
    """A town, region or country from KNOWN_PLACES, or a compound town name (« saint-cyr », « villers-sur-mer »)."""
    f = _fold(q)
    if f in KNOWN_PLACES:
        return True
    return bool(
        re.fullmatch(r"(?:saint|sainte|st|ste)-[a-z'-]+|[a-z']+-(?:sur|en|le|la|les|de|d'|lès|les|sous)-[a-z'-]+", f)
    )


# « carte de vœux », « carte des vins », « carte de crédit »: a card or a list, never a map
_NOT_A_MAP_CARD = re.compile(
    r"\bcartes?\s+(?:de\s+|des\s+|d')?(?:v[œo]e?ux|vins?|cr[ée]dit|s[ée]jour|membres?|restaurant|menus?|desserts|"
    r"boissons|identit[ée]|transport|navigo|d[ée]bit|paiement|r[ée]seau|m[ée]moire|[ée]lecteur|professionnelle|"
    r"blanche|jeux?|t[ée]l[ée]phone|carburant|essence|embarquement|abonnement|fid[ée]lit[ée]|r[ée]duction|"
    r"anniversaire|remerciements?|condol[ée]ances|f[ée]licitations|no[ëe]l|invitation|achat|stationnement|"
    r"[ée]tudiante?|europ[ée]enne d'assurance|grise|vitale|bancaire|cadeau|visite|presse|famille|senior|jeune)\b",
    re.I,
)


# « draw a bar chart in Python », « a progress bar in React », « bar chart in Excel »: a figure or a piece of
# interface, never a bar to find near « Python » (web end-to-end audit of run_python, 09/12/2026)
_NOT_A_BAR = re.compile(
    r"\b(?:bar\s*(?:charts?|graphs?|plots?|diagrams?|codes?|race)|(?:stacked|grouped|horizontal|vertical|error)\s+bars?|"
    r"(?:progress|nav(?:igation)?|tool|side|menu|status|scroll|search|title|task|address|space|tab)[\s-]?bars?)\b",
    re.I,
)


def _person(q: str) -> bool:
    if _PERSON_WORDS.search(q):
        return True
    words = re.findall(r"[\wÀ-ÿ'-]+", q)
    for i, w in enumerate(words):  # "Paul", "Paul Martin", "contrat de Jean Dupont"
        if w.lower() in FIRST_NAMES and w[:1].isupper():
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if not nxt or nxt[:1].isupper():
                return True
    return False


def _not_a_place(q: str) -> bool:
    """The object names a document, a meeting, an office notion or a person: no place intent at all."""
    return bool(_DOC_TARGET.search(q) or (_person(q) and not _LANDMARK.search(q)))


def _placey(q: str) -> bool:
    """A place-like target worth an automatic call: a proper noun, a landmark noun, an address or a kind."""
    from birds.harness.geo import looks_like_address

    if looks_like_address(q) or _LANDMARK.search(q) or _kind_in(q):
        return True
    if any(w[:1].isupper() for w in re.findall(r"[\wÀ-ÿ'-]+", q)):
        return True
    # typed all lowercase on a phone: « boutique du pilote a toussus », « garage martin à saint-cyr »
    return bool(re.search(r"\s(?:à|a|au|aux|in|near|pr[eè]s\s+de)\s+[a-zà-ÿ][\wà-ÿ'-]{2,}(?:[\s-][\wà-ÿ'-]+){0,3}$", q))


def _kind_in(q: str) -> bool:
    return any(re.search(rf"\b(?:{rx})\b", q, re.I) for rx, _ in KINDS)


_HOWTO = re.compile(
    r"^\s*(?:comment (?:faire|ajouter|cr[ée]er|changer|modifier|ins[ée]rer)|how (?:do|can|to) "
    r"(?:i |you )?(?:add|create|change|insert|make))\b",
    re.I,
)


_DEICTIC = re.compile(
    r"(?:là|la|ici|là-bas|here|there|it|chez (?:lui|elle|eux|moi|nous)|cet endroit|ce lieu|cette adresse|"
    r"this place|that place)",
    re.I,
)


_URL = re.compile(r"\bhttps?://\S+|\bwww\.\S+", re.I)
_PERSON_HOME = re.compile(
    r"\b(?:o[uù] (?:habite|vit|loge|demeure)\w*|where (?:does|do|did) .{1,60}? (?:live|stay)|"
    r"adresse (?:perso\w*|priv[ée]e|du domicile)|home address)\b",
    re.I,
)


def _plural(words: str) -> bool:
    """« pharmacies », « hôtels », « bureaux »: the first word is plural. « la gare de Lyon » names one place."""
    first = (words or "").split()[0] if (words or "").split() else ""
    return first.lower().endswith(("s", "x"))


def _kind_of(word: str) -> str:
    for rx, key in KINDS:
        if re.fullmatch(rx, word.strip(), re.I):
            return key
    return ""


def _clean_name(text: str) -> str:
    t = re.split(
        r"\s+(?:et|and|puis|then|pour|for|avec|with)\s+(?:me\s+|moi\s+)?(?:fais|fait|donne|dis|"
        r"pr[ée]pare|écris|ecris|envoie|make|give|tell|write|send)\b",
        text,
        maxsplit=1,
        flags=re.I,
    )[0]
    t = re.split(r"[?!.;\n]|\s+[-–—]\s+|,\s+(?:et|and|fais|donne|make|give)\b", t, maxsplit=1)[0]
    return " ".join(t.split()).strip(" ,:'\"")


def _ok(name: str) -> bool:
    return 2 <= len(name) <= 80 and not _NEVER.search(name)


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _placey_item(item: str) -> bool:
    """One item of a list: a postal address, a known town, a landmark or a capitalised name; never a person, a
    document or an office notion."""
    from birds.harness.geo import looks_like_address

    if not (2 <= len(item) <= 120) or _NEVER.search(item) or _not_a_place(item) or _APPS.fullmatch(item):
        return False
    if _POSSESSIVE.match(item) or _Q2_NOT_PLACE.fullmatch(item):
        return False
    if looks_like_address(item) or known_place(item):
        return True
    first = item.split()[0]
    if first[:1].islower() and not (_LANDMARK.match(item) or _kind_in(first) or known_place(first)):
        return False  # « ventes de Lyon », « clients de Lille »: a figure or a group of people, not a place
    return bool(_LANDMARK.search(item) or _placey(item))


# « distance entre la Terre et la Lune », « how far is the Moon »: the sky and the planets are never geocoded (Mars is
# also a commune, Jupiter a town in Florida); a known false trigger, left to the model
_SKY = re.compile(
    r"^(?:la\s+|le\s+|l'|the\s+|plan[eè]te\s+|planet\s+)?(?:terre|lune|soleil|mars|jupiter|v[ée]nus|saturne|mercure|"
    r"neptune|uranus|pluton|earth|moon|sun|venus|saturn|mercury|pluto|voie\s+lact[ée]e|milky\s+way|"
    r"galaxie|galaxy|androm[eè]de|andromeda|alpha\s+du\s+centaure|alpha\s+centauri|station\s+spatiale|iss)$",
    re.I,
)


def _sure_place(q: str) -> bool:
    """A place whatever the sentence: a postal address, a known town or a landmark noun (never a capital alone)."""
    from birds.harness.geo import looks_like_address

    return not _SKY.match(q.strip()) and bool(looks_like_address(q) or known_place(q) or _LANDMARK.search(q))


def _pair_of_places(a: str, b: str) -> bool:
    """Both ends of « distance entre A et B » are places: one surely, the other at least a proper noun. « la Terre et
    le Soleil », « Mars et Jupiter »: not a map; the model chooses."""
    if any(_SKY.match(x.strip()) for x in (a, b)):
        return False
    return all(_placey(x) or known_place(x) for x in (a, b)) and any(_sure_place(x) for x in (a, b))


def _map_extras(text: str, t: str) -> Intent | None:
    """Lists of places, distances between two places and « autour de moi » (birds.harness.mapwords)."""
    from birds.harness import mapwords

    d = mapwords.distance(t)
    items = mapwords.place_list(text)
    if items and len(items) == 2 and isinstance(d, tuple):
        items = None  # « distance entre Bordeaux et Toulouse »: two places and their distance, not a list
    if items and len(items) == 2 and re.match(r"^(?:itin[ée]raire|trajet|route|directions?)\b", t, re.I):
        items = None  # « trajet lille bruxelles »: a route (start, then destination)
    if items:
        good = [i for i in items if _placey_item(i) and not _SKY.match(i)]
        if not mapwords.map_cue(text) and not all(_sure_place(i) for i in items):
            good = []  # « distance en km entre la Terre et la Lune »: a distance word alone needs sure places
        # place_list already asked for a map word (« carte », « situe »…) unless every item is a postal address
        if len(good) == len(items) and len(items) >= 2:
            args = {"query": " ; ".join(items)}
            rest = t
            for i in items:  # « rue du Circuit » is a place, not an ask for a visit order
                rest = rest.replace(i, " ")
            if plan := mapwords.plan_of(rest):
                args["plan"] = plan
            return Intent("find_places", args, keep_web=False, mode="list")
    if _kind_in(t) and mapwords.near_me(t):
        return Intent("find_places", None, keep_web=False, mode="ask")
    if d == "here":
        return Intent("find_places", None, keep_web=True)
    if d:
        a, b = (_clean_name(x) for x in d)
        if _ok(a) and _ok(b) and not _not_a_place(a) and not _not_a_place(b) and not _POSSESSIVE.match(a) \
                and not _POSSESSIVE.match(b):  # fmt: skip
            if _pair_of_places(a, b):
                return Intent("find_places", {"query": b, "near": a}, keep_web=False, mode="route")
    if re.match(r"^comment\s+(?:venir|aller|se\s+rendre)\s+chez\s+(?:vous|toi|nous|eux)\b", t, re.I):
        return Intent("find_places", None, keep_web=True)  # « comment venir chez vous » : the place is not said
    return None


# « Ajoute 12 rue de la Paix à mon CV », « corrige l'adresse 10 rue de Rivoli dans le courrier »: an address put in
# a document is an edit, not an ask for where it is; with no where-is or map cue, the model chooses
_EDIT_ASK = re.compile(
    r"^\W*(?:(?:peux-tu|pouvez-vous|tu\s+peux|can\s+you|could\s+you|please)\s+)?(?:ajoute[rz]?|rajoute[rz]?|"
    r"mets?\s+[àa]\s+jour|mettre\s+[àa]\s+jour|actualise[rz]?|r[ée]dige[rz]?|[ée]cri[st]|[ée]crire|corrige[rz]?|"
    r"modifie[rz]?|remplace[rz]?|ins[èe]re[rz]?|change[rz]?|reformule[rz]?|traduis|update|add|write|fix|correct|"
    r"insert|replace|edit|rewrite|translate)\b"
    r"|\b(?:CV|curriculum|signature|lettre\s+de\s+motivation|en-t[êe]te|pied\s+de\s+page|r[ée]sum[ée]|resume|"
    r"courrier|facture|devis|contrat|mail|e-mail|email|document|fichier|tableau|slide|diapo)\b",
    re.I,
)
# the food or the trade itself, not a place to go (« recette de pizza », « histoire de la pizza », « calories dans
# une pizza », « pizza recipe »): a known false trigger of find_places on a kind word (router veto, 02/12/2026)
FOOD_TOPIC = re.compile(
    r"\b(?:recettes?|recipes?|histoire|history|origines?|origins?|calories?|kcal|ingr[ée]dients?|ingredients?|"
    r"p[âa]te\s+[àa]|dough|cuisson|cuire|bake|baking|fai(?:re|s)\s+(?:une|des|la|ma)\s+(?:pizza|p[âa]te)|"
    r"(?:make|making)\s+(?:a\s+)?pizza|po[èe]mes?|poems?|sondages?|polls?|quiz|blagues?|jokes?|"
    r"(?:est|is)(?:-elle|-il)?\s+(?:it\s+)?(?:italienne?|italian|bonne?|healthy|saine?)|nutrition\w*|r[ée]gime|diet)\b",
    re.I,
)
_WHERE_CUE = re.compile(
    r"\b(?:o[uù]|where|cartes?|maps?|plan\s+d'acc[èe]s|itin[ée]raire|trajet|localise\w*|situe\w*|locate|"
    r"comment\s+(?:aller|venir|se\s+rendre)|how\s+(?:do\s+i\s+|to\s+)?get|directions?|distances?|loin|far|"
    r"autour|pr[eè]s\s+d|near|proches?)\b",
    re.I,
)


# « corrige ce texte et trouve-moi un restaurant à Lyon »: the place is asked for, whatever else is to write
_FIND_VERB = re.compile(r"\b(?:trouve\w*|cherche\w*|recherche\w*|recommande\w*|conseille\w*|indique\w*|find|"
                        r"look(?:ing)?\s+for|search\s+for|recommend|suggest)\b", re.I)  # fmt: skip


def places(text: str, lang: str = "fr") -> Intent | None:
    raw = " ".join(_URL.sub(" ", text or "").split())
    if not raw or _NEVER.search(raw) or _NOT_A_MAP_CARD.search(raw) or _HOWTO.search(raw) or _PERSON_HOME.search(raw):
        return None
    if _NOT_A_BAR.search(raw):
        return None
    if _EMAIL.search(raw):
        return None  # « envoie à cette adresse : paul@example.com »: an e-mail address, never a map
    t = normalise(raw)
    extra = _map_extras(_URL.sub(" ", text or ""), t)
    if extra is not None:
        return extra
    m = _RX_LIST.search(t)
    if m:
        items = [
            i.strip(" .") for i in re.split(r"[,;\n]|\s+et\s+|\s+and\s+|\s+-\s+", m.group("list")) if i.strip(" .")
        ]
        items = [_clean_name(i) for i in items]
        items = [i for i in items if _ok(i) and not _not_a_place(i)]
        if 2 <= len(items) <= 5:
            return Intent("find_places", {"query": " ; ".join(items)}, keep_web=True, mode="list")
    m = _RX_NEAREST.search(t) or _RX_NEAR.search(t)
    if (
        m
        and m.re is _RX_NEAR
        and not _plural(m.group("kind"))
        and re.match(
            r"\s+(?:(?:de\s+la\s+|de\s+l'|de\s+|du\s+|des\s+|d')(?:[A-ZÀ-Ý]|ville\b)|[A-ZÀ-Ý][\wÀ-ÿ'-]+\s+(?:à|a|in)\s)",
            t[m.end("kind") :],
        )
    ):
        m = None  # « l'hôtel de la Paix à Genève », « l'hôtel Negresco à Nice »: one named place, looked up whole
    if (
        m
        and re.search(r"itin[ée]raire|trajet|comment (?:aller|se rendre)|directions?|how (?:do i |to )?get", t, re.I)
        and not re.search(r"pr[eè]s d|autour d|[àa] c[ôo]t[ée] d|proches? d|alentours|near|around|close to", t, re.I)
    ):
        m = None  # « itinéraire de la gare de Lyon à la tour Eiffel »: a route, the « à » is its destination
    if m:
        near = _clean_name(m.group("near"))
        kind = _kind_of(m.group("kind"))
        if kind and _DEICTIC.fullmatch(near):  # "près de là": the place is in the conversation, not in these words
            return Intent("find_places", None, keep_web=False)
        if kind and _ok(near):
            if _not_a_place(near) or re.match(r"chez\b", near, re.I):  # "près de chez Paul": a private home
                return None
            if (m.re is _RX_NEAR and _EDIT_ASK.search(raw) and not _WHERE_CUE.search(raw)
                    and not _FIND_VERB.search(raw)):  # fmt: skip
                # « fais-moi un CV… 3 ans d'expérience au café de la gare à Nantes » (live 09/12/2026: a place
                # search started on « cafe », and the CV was refused): a place named in something to write is its
                # content; with no where-is cue the model chooses
                return None
            return Intent("find_places", {"query": kind, "near": near}, keep_web=False, mode="near")
    m = _RX_ROUTE.search(t)
    if m:
        a, b = _clean_name(m.group("a")), _clean_name(m.group("b"))
        if _ok(a) and _ok(b):
            if _not_a_place(a) or _not_a_place(b):
                return None
            if _placey(a) and _placey(b):
                return Intent("find_places", {"query": b, "near": a}, keep_web=False, mode="route")
            return Intent("find_places", None, keep_web=True)
    m = _RX_ROUTE1.search(t)
    if m:
        b = _clean_name(m.group("b"))
        parts = re.split(r"\s+(?:depuis|en partant d(?:e|u|es)|from)\s+" + _ART, b, maxsplit=1, flags=re.I)
        if len(parts) == 2:  # « comment aller à la tour Eiffel depuis la gare de Lyon »: destination, then start
            dest, origin = _clean_name(parts[0]), _clean_name(parts[1])
            if _ok(dest) and _ok(origin) and not _not_a_place(dest) and not _not_a_place(origin):
                return Intent("find_places", {"query": dest, "near": origin}, keep_web=False, mode="route")
        if _ok(b):
            if _not_a_place(b):
                return None  # "comment aller à l'essentiel dans une présentation"
            if _placey(b):
                return Intent("find_places", {"query": b}, keep_web=False, mode="route")
            return Intent("find_places", None, keep_web=True)
    from birds.harness.geo import find_address

    addr = find_address(raw)  # a typed postal address wins over "où est ..." (BAN geocodes it exactly)
    # a postal address typed alone (« 10 rue de Rivoli, 75001 Paris ») is an ask for where it is
    alone = addr and len(addr) >= 0.6 * len(t.strip(" ?!.")) and len(t) <= 160
    if addr and _EDIT_ASK.search(raw) and not _WHERE_CUE.search(raw):
        return None  # an address written into a CV, a signature, a letter: an edit; the model chooses
    if addr and (_PLACE_WORD.search(raw) or alone):
        addr = re.sub(r"\s+(?:à|a|in)\s+(?=[A-ZÀ-Ý])", " ", addr)
        return Intent("find_places", {"query": addr}, keep_web=False, mode="address")
    m = _RX_KIND_OF.match(t)
    if m and _plural(m.group("kind")) and not _NOT_TOWN.match(m.group("near")) and _ok(m.group("near")):
        near = _clean_name(m.group("near"))
        if not (near[:1].isupper() or known_place(near)):  # « les restaurants du coin »: where is not said
            return Intent("find_places", None, keep_web=True)
        return Intent(
            "find_places",
            {"query": _kind_of(m.group("kind")), "near": _clean_name(m.group("near"))},
            keep_web=False,
            mode="near",
        )
    m = _RX_ROUTE_BARE.match(t)
    # « trajet client fournisseur », « itinéraire marketing digital »: two words are a route only when both are
    # towns (known, or capitalised) or joined by an arrow or a dash
    stops = m and (re.search(r"[-–>→]\s*\S+$", t[m.end("a"):]) or all(
        known_place(m.group(k)) or m.group(k)[:1].isupper() for k in ("a", "b")))  # fmt: skip
    if m and stops and not _NOT_STOP.match(m.group("a")) and not _NOT_STOP.match(m.group("b")):
        if not _not_a_place(m.group("a")) and not _not_a_place(m.group("b")):
            return Intent("find_places", {"query": m.group("b"), "near": m.group("a")}, keep_web=False, mode="route")
    m = _RX_WHERE.search(t) or _RX_SITUE_MAP.search(t)
    if m:
        g = next((k for k in ("q", "q2", "q3") if m.groupdict().get(k)), "q2")
        q = _clean_name(m.group(g))
        if re.fullmatch(r"(?:il|elle|ça|ca|it|they|là|la)", q, re.I):
            return Intent("find_places", None, keep_web=True)
        # « mets ça sur la carte », « ajoute ce point sur la carte »: a verb and a pointer, the place is elsewhere
        if g == "q2":  # « mets Lyon sur la carte »: the verb is not part of the place
            q = re.sub(r"^(?:mets?|ajoute|place|positionne|affiche|montre|marque|put|add|show)\s+", "", q, flags=re.I)
        if g == "q2" and (_Q2_NOT_PLACE.search(q) or not (_placey(q) or known_place(q))):
            return Intent("find_places", None, keep_web=True)
        if not _ok(q) or _not_a_place(q) or _NOT_TARGET.match(q):
            return None  # "où est le contrat de Paul Martin", "where is the Q3 report": not a place at all
        landmark = bool(_LANDMARK.search(q) or _kind_in(q))
        words = re.findall(r"[\wÀ-ÿ'-]+", q)
        if _POSSESSIVE.match(q):  # « où est ma commande », « où est mon hôtel »: never geocoded as written
            return Intent("find_places", None, keep_web=True) if landmark else None
        if not landmark and all(w.lower() in FIRST_NAMES for w in words):
            return None  # « ou est sophie »: a person
        # « les parkings de aix », « pharmacies à Lyon »: a plural kind of place in a town is a "near" search;
        # a singular one names a place (« la gare de Lyon », « le musée d'Orsay »), looked up whole
        kn = re.match(r"(?P<kind>.+?)\s+(?:de|du|d'|à|a|au|aux|in|of)\s*(?P<near>[^\s].*)$", q, re.I)
        if kn and _kind_of(kn.group("kind")) and _plural(kn.group("kind")) and len(kn.group("near")) >= 3:
            return Intent(
                "find_places",
                {"query": _kind_of(kn.group("kind")), "near": _clean_name(kn.group("near"))},
                keep_web=False,
                mode="near",
            )
        ranked = _RX_OF.match(q)  # « où sont les 3 meilleures pizzerias de Paris »: the kind, ranked, in a town
        if ranked and (ranked.group("rank") or ranked.group("rank2")) and _kind_of(ranked.group("kind")) and _ok(
            ranked.group("near")
        ):
            near = _clean_name(ranked.group("near"))
            # the rank stays in the query (« pizza les meilleures »): the tool tells the model OSM holds no ratings,
            # and the harness reads the web for the ranking (agent.py, « ranked »)
            return Intent("find_places", {"query": _kind_of(ranked.group("kind")) + " les meilleures", "near": near},
                          keep_web=True, mode="near")  # fmt: skip
        if _APPS.fullmatch(q):
            return None  # « où est Excel ? », « ou est outlook »: software, never a place
        # a bare town typed in lowercase (« ou est nantes », « where is lyon »): no article and a known town
        before = t[: m.start(g)]
        bare = not _ARTICLE_BEFORE.search(before)
        town = bare and bool(_TOWNISH.fullmatch(q)) and known_place(q)
        # « où est Dupont ? », « où est Martin ? »: one capitalised word that is no known town may be a surname
        lone = (
            bare
            and len(words) == 1
            and "-" not in q
            and not landmark
            and not known_place(q)
            and not re.search(r"(?:ville|city|town|commune)\s+(?:de\s+|d'|of\s+)$", before, re.I)
        )
        if lone and not _MAP_ASK.search(t):
            return Intent("find_places", None, keep_web=True)
        # an explicit map ask (« carte de la bretagne ») still needs a place-like target: never « carte de X pour … »
        explicit = _MAP_ASK.search(t) and (_placey(q) or known_place(q))
        if _placey(q) or town or explicit:
            return Intent("find_places", {"query": q}, keep_web=False, mode="where")
        return Intent("find_places", None, keep_web=True)
    if _HINT.search(raw):
        if _DOC_TARGET.search(raw) and not re.search(r"\b(?:carte|map|itin[ée]raire|plan d'accès)\b", raw, re.I):
            return None
        return Intent("find_places", None, keep_web=True)
    return None


def ask_kind(text: str) -> str:
    """The kind of place of an « autour de moi » ask (« une pharmacie près de moi » -> 'pharmacy'), or ''."""
    m = re.search(rf"\b{_KIND}\b", normalise(text or ""), re.I)
    return _kind_of(m.group("kind")) if m else ""


# « les 3 meilleures pizzerias de Paris », « best bakeries of Lyon »: a ranked or plural kind « de » a place. Never a
# singular kind alone (« gare de Lyon », « école des Mines » are names).
RANKED = re.compile(r"\b(?:meilleur|mieux\s+not|best\b|top\b|top[- ]rated|most\s+popular|populaires?\b)", re.I)
_RX_OF = re.compile(
    r"^(?:(?:les|des|the|la|le|l'|une?|a)\s*)?(?:\d+\s+)?(?P<rank>(?:meilleur(?:es|e|s)?|mieux\s+not[ée]e?s?|"
    r"plus\s+r[ée]put[ée]e?s?|best|top(?:[- ]rated)?|"
    r"most\s+popular)\s+)?(?:\d+\s+)?" + _KIND
    # « la pizzeria la plus réputée de Lyon », « la pharmacie la mieux notée de Rennes »: the rank after the kind
    + r"(?:\s+(?P<rank2>(?:la|le|les)\s+(?:plus\s+r[ée]put[ée]e?s?|mieux\s+not[ée]e?s?|plus\s+populaires?)))?"
    + r"\s+(?:de\s+(?:la\s+|l')?|du\s+|des\s+|d'|of\s+(?:the\s+)?)" + _NAME.format("near") + r"$",
    re.I,
)


def split_near(query: str) -> tuple[str, str] | None:
    """'restaurants près de la gare de Lyon' -> ('restaurant', 'gare de Lyon'), for a model's call without near;
    '3 meilleures pizzerias de Paris' -> ('pizza', 'Paris')."""
    q = normalise(query)
    m = _RX_NEAR.search(q)
    if not m:
        m = _RX_OF.match(q.strip(" ?!."))
        if not m or not (m.group("rank") or m.group("rank2") or re.search(r"(?:s|x)$", m.group("kind"), re.I)):
            return None
    kind, near = _kind_of(m.group("kind")), _clean_name(m.group("near"))
    return (kind, near) if kind and near else None


# ---------------------------------------------------------------- company


def luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return total % 10 == 0


_SIRET = re.compile(r"(?<!\d)(\d{3}[  ]?\d{3}[  ]?\d{3}[  ]?\d{5})(?!\d)")
_SIREN = re.compile(r"(?<!\d)(\d{3}[  ]?\d{3}[  ]?\d{3})(?![\d])")
_SIREN_WORD = re.compile(r"\b(?:siren|siret|n° d'entreprise|num[ée]ro d'entreprise|registre|rcs)\b", re.I)
_COMPANY_ASK = re.compile(
    r"(?i:fiche|infos?|informations|renseignements|siren|siret|kbis|coordonn[ée]es|adresse|si[èe]ge|qui est|"
    r"c'est quoi|what is|about|tout sur|details? (?:on|of)|record|profile|look up|lookup)\s+(?:de\s+|sur\s+|du\s+|de la\s+|de l'|of\s+|on\s+)?"
    r"(?:la soci[ée]t[ée]|l'entreprise|la bo[iî]te|notre client|notre fournisseur|le client|le fournisseur|"
    r"the company|our client|our supplier|the supplier|the client)\s+"
    r"(?P<name>[A-Z0-9À-Ý][\w&'.\- ]{1,60})"
)
_COMPANY_HINT = re.compile(  # register cues only: "un fournisseur", "le restaurant d'entreprise" are ordinary words
    r"\b(?:siren|siret|kbis|raison sociale|company register|registre du commerce|rcs|n° tva|num[ée]ro de tva|"
    r"fiche (?:de la |d'une )?(?:soci[ée]t[ée]|entreprise)|infos? sur (?:la soci[ée]t[ée]|l'entreprise)|"
    r"(?:dirigeants?|chiffre d'affaires|effectifs?) de (?:la soci[ée]t[ée]|l'entreprise))\b",
    re.I,
)


# « qui dirige Michelin ? », « chiffre d'affaires de Leroy Merlin », « combien de salariés chez Doctolib »: a register
# question about a named company (capitalised, never a month, a quarter or a company form), or after a company noun
_COMPANY_ASK2 = re.compile(
    r"(?i:qui dirige|dirigeants?\s+(?:de|d'|du|chez)|chiffres? d'affaires\s+(?:de|d'|du)|\bCA\s+(?:de|d'|du)|"
    r"effectifs?\s+(?:de|d'|du|chez)|combien de salari[ée]s\s+(?:chez|[àa]|dans)|"
    r"(?:siren|siret|kbis|n° tva|num[ée]ro de tva)\s+(?:de|d'|du|chez)|who runs|who owns|revenue of)\s*"
    r"(?:(?i:la soci[ée]t[ée]|l'entreprise|la bo[iî]te|le groupe|the company)\s+(?P<lname>[\w&'.\- ]{2,60})|"
    r"(?!(?i:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|"
    r"january|february|march|april|june|july|august|september|october|november|december|Q[1-4]|T[1-4])\b)"
    r"(?!(?:PME|TPE|ETI|SARL|SAS|SA|SCI|SASU|EURL)\b)(?P<name>[A-ZÀ-Ý][\w&'.\- ]{1,60}))"
)
# « fiche entreprise doctolib »: a lowercase name only after an explicit company noun
_COMPANY_ASK_LOW = re.compile(
    r"(?i:\b(?:fiche|infos?|informations|renseignements)\s+(?:de\s+|sur\s+|du\s+)?"
    r"(?:la soci[ée]t[ée]|l'entreprise|entreprise|soci[ée]t[ée])\s+(?:(?:de\s+la|de\s+l'|de|du|d')\s*"
    r"(?:soci[ée]t[ée]|entreprise|bo[iî]te)?\s+)?(?P<lname>[a-z0-9à-ÿ][\w&'.\- ]{1,60}))"
)
# « explique ce qu'est un numéro SIREN », « comment trouver le siret d'une entreprise ? »: about the register
_DEFINE = re.compile(
    r"\b(?:explique\w*|qu'est-ce qu|c'est quoi une?|comment (?:trouver|obtenir|lire|v[ée]rifier)|what is an?|"
    r"how (?:do i |to )?(?:find|get))\b",
    re.I,
)


def _company_name(name: str) -> str:
    return re.split(
        r"[?!.,;:]|\s+(?:et|and|pour|for|à|a|en|in|stp|svp|depuis|since|chez|sur|on|ce|cette|cet|ces|this|last|"
        r"l'an|l'ann[ée]e|le mois|la semaine|aujourd'hui|today|hier|demain|janvier|f[ée]vrier|mars|avril|mai|juin|"
        r"juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre|(?:19|20)\d\d)\b",
        name,
        maxsplit=1,
        flags=re.I,
    )[0].strip(" '")


# « effectifs de Lyon », « CA du Nord », « CA de Marc », « qui dirige Marketing / Projet Atlas »: a place, a person,
# a team or a project is an internal question, never a register lookup
_NOT_A_COMPANY = re.compile(
    r"^(?:nord|sud|est|ouest|north|south|east|west|centre|r[ée]gion|zone|secteur|marketing|rh|hr|ventes?|sales|"
    r"finances?|it|dsi|daf|informatique|direction|juridique|legal|compta\w*|achats?|communication|commercial|support|"
    r"logistique|production|qualit[ée]|sav|r&d|ressources humaines|engineering|produit|product|ops|op[ée]rations|"
    r"(?:projet|project|[ée]quipe|team|service|d[ée]partement|department|p[ôo]le|agence|site|magasin|boutique)\b.*)$",
    re.I,
)


def _internal_name(name: str) -> bool:
    return bool(_NOT_A_COMPANY.match(name) or known_place(name) or name.lower() in FIRST_NAMES)


def company_id(text: str) -> str:
    """A Luhn-valid SIRET (14 digits) or SIREN (9 digits) written in ``text``, digits only, or ''."""
    for rx in (_SIRET, _SIREN):
        for m in rx.finditer(text or ""):
            d = re.sub(r"\D", "", m.group(1))
            if luhn(d):
                return d
    return ""


def company(text: str, lang: str = "fr") -> Intent | None:
    raw = " ".join(_URL.sub(" ", (text or "").replace("’", "'")).split())
    if not raw or _HOWTO.search(raw):
        return None
    ident = company_id(raw)
    if ident and (_SIREN_WORD.search(raw) or _COMPANY_HINT.search(raw) or len(raw) < 40):
        return Intent("find_company", {"name": ident})
    m = _COMPANY_ASK.search(raw)
    if m:
        name = re.split(r"[?!.,;:]|\s+(?:et|and|pour|for|à|a|en|in)\s+", m.group("name"), maxsplit=1)[0].strip(" '")
        if 2 <= len(name) <= 60:
            return Intent("find_company", {"name": name})
    for rx in (_COMPANY_ASK2, _COMPANY_ASK_LOW):
        m = rx.search(raw)
        if m:
            name = _company_name(m.groupdict().get("name") or m.group("lname") or "")
            if m.groupdict().get("name") and _internal_name(name):
                break  # an internal KPI or org question: no register lookup
            if 2 <= len(name) <= 60:
                return Intent("find_company", {"name": name})
    if _COMPANY_HINT.search(raw) and not _DEFINE.search(raw):
        return Intent("find_company", None)
    return None


# ---------------------------------------------------------------- currencies

CURRENCIES = (
    "EUR USD JPY BGN CZK DKK GBP HUF PLN RON SEK CHF ISK NOK TRY AUD BRL CAD CNY HKD IDR ILS INR KRW MXN MYR NZD "
    "PHP SGD THB ZAR"
).split()
_CUR_WORDS: list[tuple[str, str]] = [
    (r"€|euros?|eur", "EUR"),
    (r"\$|us\$|dollars?\s+(?:am[ée]ricains?|us)|dollars? us|us dollars?|dollars?|usd", "USD"),
    (r"£|livres?\s+sterling|livres?|pounds?\s+sterling|pounds?|sterling|gbp", "GBP"),
    (r"¥|yens?|jpy", "JPY"),
    (r"francs?\s+suisses?|swiss\s+francs?|chf", "CHF"),
    (r"yuans?|renminbi|cny|rmb", "CNY"),
    (r"couronnes?\s+su[ée]doises?|swedish\s+kron(?:a|or)|sek", "SEK"),
    (r"couronnes?\s+danoises?|danish\s+kron(?:e|er)|dkk", "DKK"),
    (r"couronnes?\s+norv[ée]giennes?|norwegian\s+kron(?:e|er)|nok", "NOK"),
    (r"couronnes?\s+tch[èe]ques?|czech\s+korun(?:a|y)|czk", "CZK"),
    (r"zlotys?|pln", "PLN"),
    (r"dollars?\s+canadiens?|canadian\s+dollars?|cad", "CAD"),
    (r"dollars?\s+australiens?|australian\s+dollars?|aud", "AUD"),
    (r"roupies?|rupees?|inr", "INR"),
    (r"r[ée]als?\s+br[ée]siliens?|reais|brl", "BRL"),
    (r"forints?|huf", "HUF"),
    (r"livres?\s+turques?|turkish\s+liras?|lires?\s+turques?|try", "TRY"),
]
_GENERIC = ("USD", "GBP")  # « dollars », « livres »: tried after « dollars canadiens », « livres turques »
_CUR = (
    "(?:"
    + "|".join(w for w, c in _CUR_WORDS if c not in _GENERIC)
    + "|"
    + "|".join(w for w, c in _CUR_WORDS if c in _GENERIC)
    + "|"
    + "|".join(CURRENCIES)
    + ")"
)
_AMT = r"(?P<amt>\d[\d   .,]*(?:\s*(?:k|m|md|mds|million|millions|milliard|milliards|billion))?)"
_RX_FX = [
    re.compile(_AMT + r"\s*(?P<from>" + _CUR + r")\s+(?:en|in|to|into|vers|→|->)\s+(?P<to>" + _CUR + r")\b", re.I),
    re.compile(r"(?P<from>[€$£¥])\s*" + _AMT + r"\s+(?:en|in|to|into)\s+(?P<to>" + _CUR + r")\b", re.I),
    re.compile(
        r"(?:combien (?:vaut|valent|font|fait)|how much is|convertis(?:sez)?|convert)\s+"
        + _AMT
        + r"?\s*(?P<from>"
        + _CUR
        + r")\s+(?:en|in|to|into)\s+(?P<to>"
        + _CUR
        + r")\b",
        re.I,
    ),
    re.compile(
        r"(?:taux de change|cours|exchange rate)\s+(?:de l'|du |de |entre l'|entre le |entre |of |between |for )?"
        r"(?:the )?(?P<from>"
        + _CUR
        + r")\s*(?:et |en |contre |/|vs |and |to |against )?\s*(?:l'|le |la |the )?(?P<to>"
        + _CUR
        + r")\b",
        re.I,
    ),
    re.compile(r"\b(?P<from>[A-Z]{3})\s*/\s*(?P<to>[A-Z]{3})\b"),
    # « 500 yens ça fait combien en euros ? », « une facture de 3 400 USD, ça fait combien en euros ? »
    re.compile(
        _AMT + r"\s*(?P<from>" + _CUR + r")(?!\w)[^?!.]{0,40}?\bcombien\s+(?:en|in)\s+(?P<to>" + _CUR + r")\b", re.I
    ),
    # « le taux euro dollar », « taux du dollar en euros »
    re.compile(
        r"\btaux\s+(?:du\s+|de\s+l'|de\s+la\s+|de\s+)?(?P<from>"
        + _CUR
        + r")\s+(?:en\s+|contre\s+|vs\s+|et\s+(?:le\s+|l')?)?"
        r"(?P<to>" + _CUR + r")\b",
        re.I,
    ),
    # « le taux euro/livre »
    re.compile(
        r"\b(?:taux|cours|rate)\s+(?:de l'|du |de la |de |the )?(?P<from>" + _CUR + r")\s*/\s*(?P<to>" + _CUR + r")\b",
        re.I,
    ),
]
# only a source currency: the target is the euro (« combien vaut 1 000 CHF », « le cours du dollar aujourd'hui »);
# the end is anchored so « le cours du dollar depuis 2020 » (a trend) and « combien vaut 100 € en 2026 » stay out
_RX_FX_TO_EUR = [
    re.compile(
        r"(?:combien (?:vaut|valent|font|fait)|how much is|[çc]a fait combien)\s+"
        + _AMT
        + r"\s*(?P<from>"
        + _CUR
        + r")(?!\w)\s*(?:[?!.]|$)",
        re.I,
    ),
    re.compile(
        r"\b(?:cours|taux)\s+(?:actuel\s+)?(?:du|de l'|de la)\s*(?P<from>"
        + _CUR
        + r")(?!\w)\s*(?:aujourd'hui|du jour|actuel)?\s*(?:[?!.]|$)",
        re.I,
    ),
]
_RX_FX_AFTER = re.compile(
    r"^\s*" + _AMT + r"\s*(?P<from>" + _CUR + r")(?!\w)\s*,?\s*(?:[çc]a\s+(?:fait|vaut|donne)\s+combien|"
    r"combien\s+(?:[çc]a\s+(?:fait|vaut)|en\s+euros?)|c'est\s+combien|that'?s\s+how\s+much|is\s+how\s+much)"
    r"(?:\s+en\s+euros?|\s+in\s+euros?)?\s*[?!.]*\s*$",
    re.I,
)
# money in the words: an offer of convert_currency needs it (« convertis ce fichier en PDF » is not money). ISO codes
# are case-sensitive: the English word « try » is not TRY.
_CUR_ANY = re.compile(
    r"[€$£¥]|\b(?i:euros?|dollars?|livres? sterling|francs? suisses?|yens?|devises?|currenc(?:y|ies))\b|\b(?:"
    + "|".join(CURRENCIES)
    + r")\b"
)
_FX_HINT = re.compile(r"\b(?:taux de change|exchange rate|convertis|convert)\b", re.I)
_FX_KEEP_WEB = re.compile(
    r"\b(?:historique|[ée]volution|depuis|pr[ée]vision|forecast|history|trend|news|actualit)", re.I
)


def currency_code(word: str) -> str:
    w = " ".join((word or "").strip().lower().split())
    if w.upper() in CURRENCIES:
        return w.upper()
    for rx, code in _CUR_WORDS:
        if re.fullmatch(rx, w, re.I):
            return code
    return ""


def parse_amount(text: str) -> float | None:
    """'1 200' -> 1200, '1,5 M' -> 1500000, '12.50' -> 12.5, '1.200,50' -> 1200.5."""
    s = (text or "").strip().lower().replace(" ", " ").replace(" ", " ")
    mult = 1.0
    m = re.search(r"\s*(k|md|mds|milliards?|billion|m|millions?)$", s)
    if m:
        mult = {"k": 1e3, "m": 1e6, "million": 1e6, "millions": 1e6}.get(m.group(1), 1e9)
        s = s[: m.start()]
    s = s.replace(" ", "")
    if not s or not re.fullmatch(r"\d[\d.,]*", s):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rpartition(".")[2]) == 3 and mult == 1.0):
        s = s.replace(".", "")
    try:
        return float(s) * mult
    except ValueError:
        return None


def fx(text: str, lang: str = "fr") -> Intent | None:
    raw = " ".join(_URL.sub(" ", (text or "").replace("’", "'")).split())
    if not raw:
        return None
    keep = bool(_FX_KEEP_WEB.search(raw))
    for rx in _RX_FX:
        m = rx.search(raw)
        if not m:
            continue
        a, b = currency_code(m.group("from")), currency_code(m.group("to"))
        if not a or not b or a == b:
            continue
        amt = parse_amount(m.groupdict().get("amt") or "") if m.groupdict().get("amt") else None
        args = {"from": a, "to": b}
        if amt is not None:
            args["amount"] = amt
        return Intent("convert_currency", args, keep_web=keep)
    for rx in (*_RX_FX_TO_EUR, _RX_FX_AFTER):
        m = rx.search(raw)
        if not m:
            continue
        a = currency_code(m.group("from"))
        if not a or a == "EUR":
            continue
        args = {"from": a, "to": "EUR"}
        amt = parse_amount(m.groupdict().get("amt") or "") if m.groupdict().get("amt") else None
        if amt is not None:
            args["amount"] = amt
        return Intent("convert_currency", args, keep_web=keep)
    if _FX_HINT.search(raw) and _CUR_ANY.search(raw):
        return Intent("convert_currency", None)
    return None


# ---------------------------------------------------------------- weather

_WX_NEVER = re.compile(
    r"\b(?:climat\w*|m[ée]t[ée]o\s+(?:des?\s+march[ée]s|sociale|boursi[èe]re|financi[èe]re|[ée]conomique|du moral|"
    r"interne|des ventes|des projets|du projet|de la bo[iî]te|du service|du moral|de l'entreprise|de l'[ée]quipe|"
    r"d'[ée]quipe|politique|des affaires|du business|des prix|du "
    r"recrutement|RH)|barom[èe]tre|temps\s+(?:de\s+r[ée]ponse|de\s+trajet|de\s+chargement|de\s+travail|de\s+calcul|"
    r"de\s+parole|partiel|plein|libre|r[ée]el|fort|mort|d'arr[êe]t|de\s+cycle|d'attente|de\s+lecture)|"
    r"pluie\s+de\s+(?:critiques|r[ée]clamations|commentaires|messages|mails|e-mails|notifications)|"
    r"under the weather|weather the|weather (?:a|this|the) (?:storm|crisis)|sales forecast|forecast(?:ing)? (?:of|for) "
    r"(?:sales|revenue|demand|the budget)|business climate|temp[ée]rature\s+(?:du|de la|des|of the)\s+(?:serveur|"
    r"server|cpu|processeur|gpu|moteur|machine|four|frigo|eau|mod[èe]le|model|sampling|[ée]chantillonnage)|"
    r"temperature (?:parameter|setting|of \d))\b",
    re.I,
)
_WX_ASK = re.compile(
    r"\b(?:m[ée]t[ée]o|pr[ée]visions?\s+m[ée]t[ée]o|weather|quel\s+temps|(?:le\s+)?temps\s+qu'il\s+(?:fait|fera|va\s+faire)|"
    r"il\s+fait\s+quel\s+temps|(?:va[- ]t[- ]il|il\s+va|est-ce\s+qu'il\s+va)\s+(?:pleuvoir|neiger|geler|faire\s+"
    r"(?:beau|froid|chaud|moche|doux))|pleut[- ]il|il\s+pleut|neige[- ]t[- ]il|il\s+neige|"
    r"fera[- ]t[- ]il\s+(?:beau|froid|chaud|doux)|il\s+fera\s+(?:beau|froid|chaud|doux)|fait[- ]il\s+(?:beau|froid|chaud|"
    r"doux)|temp[ée]ratures?|parapluie|umbrella|risque\s+de\s+(?:pluie|neige|gel|orage)|"
    r"(?:will|is)\s+it\s+(?:going\s+to\s+)?(?:rain|snow|be\s+(?:sunny|cold|hot|warm|nice))\w*|is\s+it\s+(?:raining|"
    r"snowing)|chances?\s+of\s+(?:rain|snow)|how\s+(?:cold|hot|warm)\s+(?:is|will)\s+it)\b",
    re.I,
)
# « il fait beau à Nice » is weather, « il fait beau ce projet » is not: the bare form needs a place after it
_WX_BARE = re.compile(r"\bil\s+fait\s+(?:beau|froid|chaud|doux)\s+(?:à|a|au|en|sur)\s+(?=\S)", re.I)
_WX_DAY = re.compile(
    r"\b(?:(?:ce|cette|this)\s+)?(?:week-?end|weekend)\b|\b(?:après-demain|apres-demain|aujourd'hui|demain|"
    r"the day after tomorrow|tomorrow|today|tonight|ce soir|ce matin|cet après-midi|cet apres-midi|ce midi|"
    r"cette nuit|this (?:morning|afternoon|evening))\b|"
    r"\b(?:(?:ce|this|next|on)\s+)?(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|"
    r"thursday|friday|saturday|sunday)(?:\s+prochain|\s+matin|\s+soir|\s+apr[èe]s-midi|\s+morning|\s+afternoon)?\b|"
    r"\b(?:le\s+|on\s+)?\d{1,2}(?:er)?\s+(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|"
    r"novembre|d[ée]cembre|january|february|march|april|may|june|july|august|september|october|november|december)\b|"
    r"\b(?:le\s+)?\d{1,2}/\d{1,2}\b|\b20\d\d-\d\d-\d\d\b",
    re.I,
)
_WX_STOP = frozenset(
    """il elle on ce cet cette ces le la les l un une moi me nous vous toi it the an us this that
    temps beau froid chaud doux moche pluie neige vent soleil orage gel météo meteo weather forecast prévision
    prévisions prevision previsions semaine week mois month matin soir nuit midi journée journee heure heures
    prochain prochaine prochains next coming demain aujourd hui today tomorrow quoi quel quelle what how faire fera
    va pleuvoir neiger there here là ici y chez maison home bureau office notre nos votre vos mon ma mes my our your
    température températures temperature temperatures parapluie umbrella risque chance chances région region coin
    rain snow sunny cold hot warm raining snowing moment instant like comme""".split()
)
_WX_CUT = frozenset(
    "et and ou or avec with pour for à a au in si if quand when est-ce va-t-il stp svp est sont is are depuis since".split()  # fmt: skip
)
# asks that are office talk, not weather: « quel temps de livraison », « quel temps faut-il pour traiter »,
# « il pleut des bugs », « le parapluie de garantie », « le projet Météo », « the weather station »
_WX_FALSE_ASK = re.compile(
    r"\bquel\s+temps\s+(?:de\s+(?!chien\b|cochon\b)|d'|du\s+|des\s+|faut|fau(?:dra|t)|met|prend|pour\s+(?:faire|traiter|"
    r"livrer|pr[ée]parer|valider|recevoir|obtenir)\b)|"
    r"\bil\s+(?:pleut|neige)\b(?!\s+(?:(?:aujourd'hui|demain|encore|toujours|beaucoup|fort|ce\s+\w+)\s+)?"
    r"(?:à|a|au|aux|en|sur)\s)|"
    r"\bparapluies?\b(?:\s+(?:de\s+(?!pluie)|publicitaires?|personnalis|logot|brand|juridique|fiscal|assuranc|"
    r"d'assurance|contractuel|social|financier|of\s))|"
    r"(?:\b(?:projets?|programmes?|produits?|stations?|applis?|applications?|app|logiciels?|modules?|dossiers?|"
    r"[ée]quipes?|clients?|offres?|op[ée]rations?|project|product|team)\s+m[ée]t[ée]o\b|\bm[ée]t[ée]o(?=\s+"
    r"(?:station|app|product|project|data|api|stations?|projet)\b)|(?-i:(?<=[a-zà-ÿ,] )M[ée]t[ée]o)\b)|"
    r"\bm[ée]t[ée]o\s+(?:du|des|de\s+la|de\s+l'|of)\s+(?:chiffre|ca\b|ventes?|budget|tr[ée]sorerie|march[ée]s?|stocks?|"
    r"bourse|cours|r[ée]sultats?|commandes?|recrutements?|carnet|sales|revenue)|"
    r"\bweather\s+(?:stations?|app|product|project|data|api|widget|service|team|startup|company)\b",
    re.I,
)
# a preposition (or « météo ») then, in a lookahead so that « pour à Lille » still sees « à Lille », the place
_WX_PLACE = re.compile(
    r"(?:\b(?:à|a|au|aux|en|sur|pour|vers|près\s+de|pres\s+de|in|at|for|near|around|de|du)\s+|\bd'|"
    r"\b(?:m[ée]t[ée]o|weather|forecast)\s+)"
    r"(?=(?:la\s+|le\s+|l'|les\s+|the\s+)?(?P<p>[\wÀ-ÿ'-]+(?:\s+[\wÀ-ÿ'-]+){0,4}))",
    re.I,
)


# « prévisions pour Lille demain matin »: « prévisions » alone is a weather ask only before a known town
_WX_FORECAST = re.compile(
    r"^(?:les\s+|the\s+)?(?:pr[ée]visions?\s+(?:pour|à|a|sur|de|du)|forecasts?\s+(?:for|in))\s+"
    r"(?:la\s+|le\s+|l'|the\s+)?(?P<p>[\wÀ-ÿ'-]+(?:\s+[\wÀ-ÿ'-]+)?)",
    re.I,
)


def _known_town(words: str) -> bool:
    from birds.harness import clock

    first = (words or "").split()[0] if (words or "").split() else ""
    return any(known_place(w) or clock.fold(w) in clock._ALIAS for w in (words, first) if w)


def _wx_place(t: str) -> str:
    """The first plausible place in ``t`` (the day words already removed), or ''."""
    for m in _WX_PLACE.finditer(t):
        words: list[str] = []
        person = False
        for w in m.group("p").split():
            lw = w.lower().strip("'")
            if lw in ("qui", "que", "who") or re.match(r"qu['’]", lw):
                person = True  # « réponds à Julie qui me demande … », « dis à Paul qu'il … »: a person, not a place
                break
            if lw in _WX_STOP or (lw in _WX_CUT and (words or lw not in ("a",))):
                break
            words.append(w)
        while words and words[-1].lower() in ("de", "du", "des", "la", "le", "les", "d'", "sur", "en", "of"):
            words.pop()
        while words and words[0].lower() in (
            "de",
            "du",
            "des",
            "la",
            "le",
            "les",
            "sur",
            "en",
            "of",
            "pour",
            "à",
            "a",
            "au",
        ):
            words.pop(0)  # « météo de Marseille »
        name = " ".join(words).strip(" '-")
        if person or len(name) < 2 or name.lower() in _WX_STOP or name.isdigit() or not _ok(name) or _not_a_place(name):
            continue
        return name
    return ""


def _wx_false(raw: str, m: re.Match) -> bool:
    """The ask word at ``m`` is part of office talk (``_WX_FALSE_ASK`` overlaps it): it does not count."""
    for f in _WX_FALSE_ASK.finditer(raw):
        if f.start() < m.end() and m.start() < f.end():
            return True
    return False


def _wx_named(place: str) -> bool:
    """A pre-call needs a real name: a capitalised word, a landmark of a named place (« gare de Lyon »), or a
    city or country of the clock table (« lyon »). « le salon de Lyon », « livraison »: offered only."""
    from birds.harness import clock

    if place[:1].isupper():
        return True
    if _LANDMARK.match(place) and re.search(r"\s[A-ZÀ-Ý]", place):
        return True
    f = clock.fold(place)
    return f in clock._ALIAS or f in clock.COUNTRIES


def weather(text: str, lang: str = "fr") -> Intent | None:
    raw = " ".join(_URL.sub(" ", (text or "").replace("’", "'")).split())
    if not raw or _WX_NEVER.search(raw) or _HOWTO.search(raw):
        return None
    asks = [m for m in _WX_ASK.finditer(raw) if not _wx_false(raw, m)]
    weak = _WX_FORECAST.search(normalise(raw))
    if weak and not asks and not _known_town(weak.group("p")):
        weak = None  # « prévisions pour Q3 », « prévisions pour Danone »: business forecasts
    if not (asks or weak or _WX_BARE.search(raw)):
        return None
    if (
        re.search(r"\btemp[ée]ratures?\b", raw, re.I)
        and not re.search(
            r"\b(?:m[ée]t[ée]o|weather|fera|fait|demain|tomorrow|aujourd'hui|today|ext[ée]rieure?|outside|degr[ée]s?|"
            r"froid|chaud|cold|hot|ce\s+week-?end|(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche))\b",
            raw,
            re.I,
        )
        and not re.search(r"\btemp[ée]ratures?\s+(?:à|a|in|at)\s+[A-ZÀ-Ý]", raw)
    ):
        return None  # « la température idéale d'un bureau » is not a forecast ask
    day_m = _WX_DAY.search(raw)
    day = " ".join(day_m.group(0).split()) if day_m else ""
    rest = _WX_DAY.sub(" ", raw) if day_m else raw
    rest = re.sub(r"\btemps\s+de\s+(?:chien|cochon)\b", "temps", rest, flags=re.I)  # an idiom, not a place
    place = _wx_place(normalise(rest))
    if not place or not _wx_named(place):
        return Intent("get_weather", None, keep_web=True)  # « le salon de Lyon »: offered, never pre-called
    args = {"place": place}
    if day and not re.fullmatch(r"(?:aujourd'hui|today)", day, re.I):
        args["day"] = day
    return Intent("get_weather", args, keep_web=False)


# ---------------------------------------------------------------- pictures of something (web images)

_IMG_NOUN = r"(?:photos?|photographies?|images?|illustrations?|pictures?|pics?|photographs?)"
_IMG_VERB = (
    r"(?:(?:est-ce que tu peux|est-ce que vous pouvez|tu peux|tu pourrais|peux-tu|pourrais-tu|pouvez-vous|"
    r"pourriez-vous|can you|could you|would you)\s+)?(?:me\s+)?"
    r"(?:montre[rz]?(?:[- ]moi|[- ]nous)?|affiche[rz]?(?:[- ]moi|[- ]nous)?|trouve[rz]?(?:[- ]moi|[- ]nous)?|cherche[rz]?(?:[- ]moi)?|"
    r"donne[rz]?(?:[- ]moi)?|envoie[rz]?(?:[- ]moi)?|je (?:veux|voudrais|souhaite|souhaiterais) (?:voir|avoir)|"
    r"j'aimerais (?:voir|avoir)|on peut voir|show(?: me| us)?|find(?: me)?|get me|give me|send me|"
    r"i(?:'d| would)? (?:like|want|love) to see|let me see|pull up)"
)
_RX_IMG = re.compile(
    r"^(?:" + _IMG_VERB + r"\s+)?(?:(?:une?|des|la|les|quelques|deux|trois|quatre|[1-4]|one|two|three|four|a|an|some|a few|few|the|any)\s+)?"
    r"(?:(?:belles?|jolies?|vraies?|nice|real)\s+)?" + _IMG_NOUN + r"\s+(?:de\s+|du\s+|des\s+|d'|of\s+)(?P<s>.+)$",
    re.I,
)
_RX_LOOKS = re.compile(
    r"^(?:et\s+|and\s+)?(?:(?:j'aimerais|je\s+voudrais|je\s+veux|on\s+peut|tu\s+peux\s+me|peux-tu\s+me|"
    r"montre(?:[- ]moi)?)\s+(?:voir|savoir|montrer)?\s*)?"
    r"(?:(?:à|a)\s+quoi\s+ressembl(?:e|ent)\s+(?P<s>.+)|what\s+(?:does|do|did)\s+(?P<s2>.+?)\s+look\s+like|"
    r"(?:show\s+me\s+|tell\s+me\s+)?what\s+(?!(?:does|do|did)\s)(?P<s3>.+?)\s+"
    r"looks?\s+like)$",
    re.I,
)
# a picture to be made, edited or put into a file: no web search (« génère une image de… », « insère une photo… »)
_IMG_MAKE = re.compile(
    r"\b(?:g[ée]n[èée]r\w*|cr[ée]e[rz]?|cr[ée]ation|dessin\w*|fais(?:-moi)?|faites|fabrique\w*|produi\w*|imagine\w*|"
    r"draw|generate|create|make|design|ins[èée]r\w*|ajout\w*|int[èée]gr\w*|mets|mettre|insert|add|retouch\w*|"
    r"recadr\w*|redimension\w*|compress\w*|convert\w*|crop|resize|edit|d[ée]cri[st]\w*|describe|analys\w*|"
    r"lis|lire|read|transcri\w*)\b",
    re.I,
)
# « image de marque », « l'image de l'entreprise », « photo de profil », « image disque », « les photos de la
# soirée »: not a picture to look up on the web
_IMG_NOT_SUBJECT = re.compile(
    r"^(?:(?:la|le|les|l'|une?|the|a|an)\s*)?(?:marques?|l'entreprise|entreprises?|soci[ée]t[ée]s?|employeur|soi|"
    r"profils?|fonds?|disques?|docker|iso|syst[èe]mes?|synth[èe]se|identit[ée]|groupe|couverture|en-t[êe]te|"
    r"signature|l'[ée]quipe|[ée]quipes?|bo[iî]te|services?|l'[ée]v[ée]nement|[ée]v[ée]nements?|soir[ée]es?|"
    r"r[ée]unions?|s[ée]minaires?|produits?|clients?|bureaux?|locaux|marketing|communication|presse|banques? "
    r"d'images|stock|[ée]cran|brand|company|profile|background|disk|cover|team|event|party|meeting|office|"
    r"product|screen|"
    r"(?:mon|ma|mes|ton|ta|tes|son|sa|ses|notre|nos|votre|vos|leurs?|ce|cet|cette|ces|my|our|your|his|her|their|"
    r"this|that|these|those|it)\b)",
    re.I,
)
_IMG_CUT = re.compile(
    r"\s*(?:[?!.;:,]|\s(?:pour|for|afin|et|and|dans|in\s+my|in\s+the|sur\s+(?:internet|le\s+web|google)|"
    r"en\s+ligne|online|s'il|stp|svp|please|merci|si possible|if possible|du web|from the web)\b).*$",
    re.I,
)


def _img_subject(s: str) -> str:
    s = _IMG_CUT.sub("", " " + (s or "").strip()).strip(" '\"")
    return re.sub(r"^(?:(?:la|le|les|une?|des|the|a|an)\s+|l')", "", s, flags=re.I).strip()


def images(text: str, lang: str = "fr") -> Intent | None:
    """« montre-moi une photo de la tour Eiffel », « à quoi ressemble le Mont-Saint-Michel », « show me a picture of
    a koala »: a web search for pictures of the subject, pre-called by the harness. Never « image de marque »,
    « droit à l'image », « génère une image de… », a file edit, a person or the user's own things."""
    raw = " ".join(_URL.sub(" ", (text or "").replace("’", "'")).split())
    if not raw or len(raw) > 160 or _IMG_MAKE.search(raw):
        return None
    t = " ".join(_POLITE.sub(" ", raw).split()).strip(" ?!.,;:")
    t = re.sub(r"^(?:bonjour|bonsoir|salut|hello|hi)\b[\s,!]*", "", t, flags=re.I)
    m = _RX_IMG.match(t)
    looks = None if m else _RX_LOOKS.match(t)
    if not (m or looks):
        return None
    head = (m.group("s") if m else looks.group("s") or looks.group("s2") or looks.group("s3")).strip()
    if _IMG_NOT_SUBJECT.match(head):
        return None
    subject = _img_subject(head)
    if not (2 <= len(subject) <= 60) or _NEVER.search(subject) or _not_a_place(subject) or _person(subject):
        return None
    if looks:
        # « à quoi ressemble un bon CV », « une journée type chez Google »: only a named thing or a landmark
        first = re.match(r"(?:(?:la|le|les|the)\s+|l')?([\wÀ-ÿ'-]+)", head, re.I)
        word = first.group(1) if first else ""
        if not (word[:1].isupper() or _LANDMARK.fullmatch(word) or known_place(word)):
            return None
    return Intent("web_search", {"query": subject}, keep_web=True, mode="images")


# ---------------------------------------------------------------- file jobs (birds/harness/filejobs.py)
# « convertis ce PDF en JPG », « fusionne ces deux PDF », « extrais les pages 2 à 4 », « passe ce CSV en Excel »: a
# vetted job of Bird's remote computer on the files of the conversation. A HINT and the fallback when the router is
# off (the model decides: catalogue entry « file_job »); the agent asks it only when Bird Runner is configured and a
# file is at hand, so « comment convertir un PDF en JPG ? » with nothing attached never reaches it. Guards: a how-to,
# an indefinite object (« convertir un PDF »), the chat's own text (« ta réponse », « ce texte ») and a request about
# the CONTENT (résume, traduis, analyse…) never start a job; a job asked WITH a content task is only offered.

_FJ_HOWTO = re.compile(
    r"^\W*(?:comment|pourquoi|how\b|why\b|what\b|which\b|quel(?:le)?s?\b|qu['e]|c'?\s?est\s+quoi|explique|explain|"
    r"est-il\s+possible|is\s+it\s+possible|peut-on|can\s+(?:one|we|i)\b|sais-tu\s+comment|do\s+you\s+know)", re.I)
_FJ_CONTENT = re.compile(
    r"\b(?:r[ée]sum\w*|synth[ée]tis\w*|synth[èe]se|tradui\w*|analys\w*|expliqu\w*|commente\w*|corrig\w*|reformul\w*|"
    r"relis|relire|compare\w*|que\s+dit|de\s+quoi\s+parle|summar\w*|translat\w*|analy[sz]\w*|explain\w*|proofread\w*|"
    r"rewrite|review|what\s+does)\b", re.I)
_FJ_CHAT = re.compile(
    r"\b(?:ce\s+texte|ce\s+message|ce\s+paragraphe|(?:ta|cette|la)\s+r[ée]ponse|ce\s+r[ée]sum[ée]|cette\s+conversation|"
    r"ce\s+que\s+tu\s+(?:viens|as)|this\s+text|this\s+paragraph|your\s+(?:answer|reply)|this\s+conversation|"
    r"what\s+you\s+(?:just\s+)?(?:said|wrote))\b", re.I)
_FJ_WRITE = re.compile(r"\b(?:scripts?|python|code|macros?|fonctions?|functions?|programmes?|programs?|tutoriel|"
                       r"tutorial|mail|e-mail|courriel)\b", re.I)  # fmt: skip
_FJ_INDEF = re.compile(
    r"\b(?:convertir|transformer|fusionner|compresser|zipper|convert|converting|merge|merging|compress|compressing)\s+"
    r"(?:un|une|des|a|an)\s+", re.I)
_FJ_CONV = (r"(?:converti\w*|transform\w*|passe[rsz]?|met[sz]?|mettre|change[rsz]?|export\w*|enregistre\w*|"
            r"sauvegarde\w*|convert\w*|turn|save|make|put|fai[st]|faites)")  # fmt: skip
_FJ_TO = r"(?:en|au\s+format|vers(?:\s+le\s+format)?|dans|to|into|as|in)\s+(?:un\s+|une\s+|des\s+|du\s+|a\s+|an\s+|one\s+)?"
_FJ_TARGET = re.compile(
    rf"\b{_FJ_CONV}\b[^.?!\n]{{0,70}}?\b{_FJ_TO}(?:(?:seul|single|fichiers?|files?|document|format)\s+){{0,2}}\.?"
    r"(?P<t>jpe?g|png|webp|images?|photos?|pictures?|xlsx|excel|csv|json|pdf)\b", re.I)
_FJ_FMT = re.compile(r"\b(jpe?g|png|webp)\b", re.I)
_FJ_SRC = (
    ("pdf", re.compile(r"\b(?:ce|cet|le|du|mon|ces|les|mes|des|this|the|my|these|those)\s+(?:(?:deux|trois|quatre|"
                       r"cinq|two|three|four|five|\d)\s+)?(?:fichiers?\s+|documents?\s+)?pdfs?\b", re.I)),
    ("image", re.compile(r"\b(?:images?|photos?|pictures?|figures?|captures?(?:\s+d'[ée]cran)?|screenshots?|scans?|"
                         r"jpe?gs?|pngs?|webp|tiff?|bmp)\b", re.I)),
    ("table", re.compile(r"\b(?:csv|tsv|xlsx|excel|classeur|tableur|spreadsheet|workbook|json)\b", re.I)),
    ("office", re.compile(r"\b(?:word|docx?|odt|rtf|powerpoint|pptx?|odp|diapos?|diaporama|slides?|deck|"
                          r"pr[ée]sentation|markdown|md|html|txt|documents?)\b", re.I)),
)  # fmt: skip
_FJ_MERGE = re.compile(r"\b(?:fusionn\w*|combin\w*|assembl\w*|r[ée]uni\w*|regroup\w*|concat[èe]n\w*|merge|join)\b", re.I)
_FJ_ONE = re.compile(r"\b(?:en|dans|into|in|to)\s+(?:un|a|one)\s+(?:seul\s+|single\s+)?(?:fichier\s+|document\s+)?pdf\b",
                     re.I)  # fmt: skip
_FJ_GENERIC = re.compile(r"\b(?:ce|cet|ces|le|les|mes|mon|this|these|those|the|my)\s+(?:(?:deux|trois|quatre|two|"
                         r"three|four|\d)\s+)?(?:fichiers?|documents?|pi[èe]ces?\s+jointes?|files?|attachments?)\b|"
                         r"-(?:le|les)\b|\b(?:it|them)\b|ci-joint|\battached\b", re.I)  # fmt: skip
# « en png », « et en JPG stp », « le même en WebP », "as png please": the whole message is a format, said right
# after a file was attached or delivered (live 09/12/2026: « en png » under a PDF was answered by reading the PDF).
# Read only with files at hand: they say what is converted, and a job they cannot feed is not started.
_FJ_BARE_FMT = re.compile(
    r"^\W*(?:(?:ok|okay|oui|et|alors|maintenant|puis|ensuite|super|parfait|merci|please|now|and|then|great|aussi|"
    r"also)[\s,!.]+){0,3}(?:(?:le|la)\s+m[êe]me(?:\s+chose)?\s+|pareil\s+|(?:the\s+)?same\s+|[çc]a\s+|it\s+|this\s+)?"
    r"(?:mais\s+|but\s+)?(?:en|au\s+format|sous\s+forme\s+d[e']\s*|to|as|in|into)\s+(?:(?:une?|an?)\s+)?(?:format\s+)?\.?"
    r"(?P<t>jpe?g|png|webp|images?|xlsx|excel|csv|json|pdf)\b(?:\s+(?:aussi|too|as\s+well|plut[ôo]t|instead))?"
    r"[\s,.!?]*(?:(?:stp|svp|s'il\s+(?:te|vous)\s+pla[iî]t|please|merci|thanks)[\s,.!?]*)?$", re.I)
# « exporte en PDF », « télécharge-le en PDF », « donne-moi le PDF », « une version PDF stp »: the whole message asks
# for the PDF of what is at hand and names nothing else. Read only with files at hand (the open deliverable, the
# document Bird just made, an attached Word file): the files say what « it » is, and a PDF alone is never converted.
_FJ_BARE_PDF = re.compile(
    r"^\W*(?:(?:ok|okay|oui|et|alors|maintenant|puis|ensuite|super|parfait|merci|please|now|and|then|great|"
    r"peux-tu|tu\s+peux|pourrais-tu|can\s+you|could\s+you)[\s,!.]+){0,3}"
    rf"(?:{_FJ_CONV}|t[ée]l[ée]charge\w*|download|donne\w*|give|envoie\w*|send|sors|sortir|g[ée]n[èe]re\w*|"
    r"generate|get|je\s+(?:veux|voudrais|souhaite)|j'aimerais|il\s+me\s+faut|i\s+(?:want|need|would\s+like)|i'd\s+like)"
    r"(?:[-\s]+(?:moi|me|nous|le|la|les|l'|it|them|[çc]a|that|this|avoir|have|faire|en\s+faire))*\s*"
    r"(?:(?:en|au\s+format|sous\s+forme\s+de|as|in|to|into)\s+)?(?:(?:une?|la|le|the|a|an|sa|son|its)\s+)?"
    r"(?:(?:version|copie|export|fichier|file|copy)\s+)?(?:(?:en|au\s+format|as|in)\s+)?\.?pdf\b"
    r"[\s,.!?]*(?:(?:stp|svp|s'il\s+(?:te|vous)\s+pla[iî]t|please|merci|thanks)[\s,.!?]*)?$", re.I)
_FJ_NUM = r"(?:\d{1,4}(?:\s*(?:-|–|à|a|au|to|through)\s*\d{1,4})?)"
_FJ_PAGES = re.compile(
    r"\b(?:extrai\w*|extract\w*|garde\w*|conserve\w*|isole\w*|sors|sortir|r[ée]cup[èe]re\w*|keep|pull\s+out|split\s+out|"
    r"s[ée]pare\w*)\b(?:[\s-]+(?:moi|me|uniquement|seulement|juste|que|only|just|out))*\s+(?:les\s+|la\s+|the\s+)?"
    rf"pages?\s+(?P<p>{_FJ_NUM}(?:\s*(?:,|et|and|&)\s*(?:(?:les\s+|la\s+|the\s+)?pages?\s+)?{_FJ_NUM})*)", re.I)
_FJ_FIRST = re.compile(
    r"\b(?:extrai\w*|extract\w*|garde\w*|conserve\w*|keep)\b[^.?!\n]{0,20}?\b(?:la\s+premi[èe]re\s+page|the\s+first\s+"
    r"page|les\s+(?P<n>\d{1,3})\s+premi[èe]res\s+pages|the\s+first\s+(?P<m>\d{1,3})\s+pages)\b", re.I)
_FJ_SHRINK = re.compile(
    r"\b(?:compress\w*|all[èe]g\w*|optimis\w*|shrink|r[ée]dui\w*\s+(?:la\s+taille|le\s+poids)|reduce\s+the\s+size|"
    r"make\b[^.?!\n]{0,30}\b(?:smaller|lighter))\b", re.I)
_FJ_ZIP = re.compile(r"(?<!d[ée])\b(?:zip(?:pe[rsz]?)?|archive\s+zip|une\s+archive|an\s+archive)\b", re.I)
_FJ_UNZIP = re.compile(r"\b(?:d[ée]zip\w*|d[ée]compress\w*|unzip\w*|extrai\w*[^.?!\n]{0,20}\b(?:zip|archive))\b", re.I)
_FJ_OCR = re.compile(r"\b(?:ocr|oc[ée]ris\w*|reconnaissance\s+(?:de\s+texte|optique)|text\s+recognition)\b", re.I)
_FJ_RESIZE = re.compile(r"\b(?:redimensionn\w*|r[ée]dui\w*|r[ée]tr[ée]ci\w*|resize|shrink|scale\s+down|downsize)\b", re.I)
_FJ_PX = re.compile(r"\b(\d{2,4})\s*(?:px|pixels?)\b", re.I)
_FJ_DPI = re.compile(r"\b(\d{2,3})\s*(?:dpi|ppp)\b", re.I)
_FJ_KIND = {".pdf": "pdf", ".csv": "table", ".tsv": "table", ".xlsx": "table", ".json": "table"}

# A literal format change only. A presentation *about* a PDF, translation,
# editable objects, selected pages and any extra instruction stay with the agent.
_FJ_DECK = r"(?:power\s?point|pptx?)"
_FJ_EXACT = re.compile(
    r"(?:(?:peux[- ]tu|tu peux|pourrais[- ]tu|pouvez[- ]vous|can you|could you|please) (?:me )?)?"
    r"(?:(?:converti\w*|convert|transform\w*|passe[rsz]?|export\w*|turn|save|met[sz]?|mettre)"
    r"(?:[- ](?:moi|le|la|it|[çc]a))? )?"
    r"(?:(?:(?:ce|cet|cette|le|la|mon|ma|this|my|the) )?(?:(?:fichier|document|attached) )?"
    rf"(?P<src>pdf|{_FJ_DECK}|pr[ée]sentation|slides?|fichier|document|file)(?: (?:joint|ci-joint|file|presentation))? ?)?"
    r"(?:en|vers|au format|to|into|as|in|→|->|=>) *(?:(?:un|une|a|an) )?"
    rf"(?:(?:format|fichier|pr[ée]sentation) )?\.?(?P<dest>pdf|{_FJ_DECK})(?: (?:file|presentation))?"
    r"(?:[ ,.:;-]+(?:[àa] l'identique|fid[èe]lement|sans (?:rien )?modifier(?: le contenu)?|"
    r"(?:en (?:conservant|gardant|respectant)|garde|conserve|sans changer) la mise en page(?: d'origine)?|"
    r"(?:une|1) (?:diapo(?:sitive)?|slide) par page|as is|faithfully|one slide per page|"
    r"(?:keeping|preserving|without changing) the (?:original )?layout))?", re.I)


def deck_conversion(text: str) -> str:
    """Unambiguous visual exports, also used to skip redrafting an attached file."""
    if not text or len(text) > 250:
        return ""
    words = unicodedata.normalize("NFC", text).replace("’", "'")
    words = " ".join(_POLITE.sub(" ", words).lower().split()).strip(" ,.?!")
    match = _FJ_EXACT.fullmatch(words)
    if not match:
        return ""
    src, dest = match["src"], match["dest"]
    if dest != "pdf" and src in ("pdf", "fichier", "document", "file", None):
        return "pdf_to_pptx"
    if dest == "pdf" and src not in (None, "pdf", "fichier", "document", "file"):
        return "office_to_pdf"
    return ""


def _fj_pages(words: str) -> str:
    parts = []
    for a, b in re.findall(r"(\d{1,4})(?:\s*(?:-|–|à|a|au|to|through)\s*(\d{1,4}))?", words):
        parts.append(f"{int(a)}-{int(b)}" if b else str(int(a)))
    return ",".join(parts)


def _fj_have(files) -> set[str]:
    """The kinds of files at hand (pdf, image, table, office), from their names."""
    from birds.harness import filejobs

    have = set()
    for n in files or ():
        low = str(n).lower()
        suffix = "." + low.rsplit(".", 1)[-1] if "." in low else ""
        if suffix in filejobs.IMAGES:
            have.add("image")
        elif suffix in _FJ_KIND:
            have.add(_FJ_KIND[suffix])
        if suffix in filejobs.OFFICE:
            have.add("office")
    return have


def file_job(text: str, lang: str = "fr", files=None) -> Intent | None:
    """The file job these words ask for: ``Intent("file_job", {"job": …, params})``, the tool merely offered
    (``args`` None) when a content task comes with it, or None. ``files``: the names at hand, when the caller knows
    them; they settle what the words leave open (« convertis-le en PDF ») and a job they cannot feed is not started."""
    from birds.harness import filejobs

    t = " ".join(unicodedata.normalize("NFC", text or "").replace("’", "'").split())
    if not t or len(t) > 400 or _FJ_HOWTO.search(_POLITE.sub(" ", t)) or _FJ_INDEF.search(t) or _FJ_CHAT.search(t):
        return None
    if _FJ_UNZIP.search(t) or _FJ_WRITE.search(t):
        return None  # an archive to open (no job for it); code, a how-to or a mail to write about files
    have = _fj_have(files)
    said = {k for k, rx in _FJ_SRC if rx.search(t)}
    generic = bool(_FJ_GENERIC.search(t))
    args: dict | None = None
    target = _FJ_TARGET.search(t)
    tgt = (target.group("t").lower() if target else "").replace("jpeg", "jpg")
    if tgt:  # the words after the target are not a source: « en JPG » names no picture at hand
        rest = t[: target.start("t")] + " " + t[target.end("t"):]
        said = {k for k, rx in _FJ_SRC if rx.search(rest)}
    if files and len(t) <= 80 and _FJ_BARE_PDF.match(t):
        # « exporte en PDF », « donne-moi le PDF »: the PDF of what is at hand (never of a PDF)
        generic, said, tgt = True, set(), "pdf"
    bare = _FJ_BARE_FMT.match(t) if files and len(t) <= 60 else None
    if bare:
        generic, said, tgt = True, set(), bare.group("t").lower().replace("jpeg", "jpg")
    elif tgt and files and not said and len(t) <= 40 and not re.search(r"\b(?:une?|des|an?|some)\b", t, re.I):
        generic = True  # « convertis en PNG » with one file at hand: that file
    if job := deck_conversion(t):
        if files is not None and (len(files) != 1 or not str(files[0]).lower().endswith(
                ".pdf" if job == "pdf_to_pptx" else (".pptx", ".ppt", ".odp"))):
            return None
        args = {"job": job}
    elif _FJ_OCR.search(t):
        args = {"job": "ocr_pdf_or_image"}
    elif (m := _FJ_PAGES.search(t)) or (m := _FJ_FIRST.search(t)):
        if "p" in m.groupdict():
            pages = _fj_pages(m.group("p"))
        else:
            n = m.group("n") or m.group("m")
            pages = f"1-{int(n)}" if n else "1"
        args = {"job": "split_pdf", "pages": pages} if pages else None
    elif _FJ_ZIP.search(t) and (generic or said or re.search(r"\b(?:tout|all|everything)\b", t, re.I)):
        args = {"job": "zip_files"}
    elif _FJ_MERGE.search(t):
        if "pdf" in said or (generic and have == {"pdf"}) or (not said and not files and re.search(r"\bpdfs?\b", t, re.I)):
            args = {"job": "merge_pdf"}
        elif "image" in said and (tgt == "pdf" or _FJ_ONE.search(t)):
            args = {"job": "images_to_pdf"}
    elif tgt in ("jpg", "png", "webp", "image", "images", "photo", "photos", "picture", "pictures"):
        at = bare or target
        near = _FJ_FMT.search(t[at.start("t"): at.end("t") + 12])  # « en images PNG »
        fmt = near.group(1).lower().replace("jpeg", "jpg") if near else ""
        src = "pdf" if "pdf" in said else "image" if "image" in said else \
            next((k for k in ("pdf", "image") if generic and have & {"pdf", "image"} == {k}), "")
        if src == "pdf" and fmt != "webp":
            args = {"job": "pdf_to_images", **({"format": fmt} if fmt else {})}
            if d := _FJ_DPI.search(t):
                args["dpi"] = int(d.group(1))
        elif src == "image" and fmt:
            args = {"job": "convert_image", "format": fmt}
            if p := _FJ_PX.search(t):
                args["max_side"] = int(p.group(1))
    elif tgt in ("xlsx", "excel", "csv", "json"):
        if "table" in said or (generic and "table" in have and not said):
            args = {"job": "convert_table", "format": "xlsx" if tgt == "excel" else tgt}
    elif tgt == "pdf":
        if "image" in said:
            args = {"job": "images_to_pdf"}
        elif said & {"office", "table"} and "pdf" not in said:
            args = {"job": "office_to_pdf"}
        elif generic and not said and have:
            job = "office_to_pdf" if "office" in have else "images_to_pdf" if have == {"image"} else ""
            args = {"job": job} if job else None
    elif _FJ_SHRINK.search(t) and ("pdf" in said or re.search(r"\bpdfs?\b", t, re.I)) and not _FJ_PX.search(t):
        args = {"job": "compress_pdf"}
        if re.search(r"\b(?:au\s+maximum|le\s+plus\s+possible|[ée]cran|as\s+(?:small|much)\s+as\s+possible|screen)\b", t, re.I):
            args["quality"] = "screen"
        elif re.search(r"\b(?:impression|imprimer|print(?:ing|er)?)\b", t, re.I):
            args["quality"] = "printer"
    elif _FJ_RESIZE.search(t) and "image" in said and (p := _FJ_PX.search(t)):
        args = {"job": "convert_image", "max_side": int(p.group(1))}
        asked = re.search(r"\b(?:en|au\s+format|to|into|as|in)\s+\.?(jpe?g|png|webp)\b", t, re.I)
        first = asked.group(1).lower() if asked else next(
            (str(n).lower().rsplit(".", 1)[-1] for n in files or () if _fj_have([n]) == {"image"}), "")
        if first.replace("jpeg", "jpg") in ("jpg", "png", "webp"):
            args["format"] = first.replace("jpeg", "jpg")  # the format asked, else the picture keeps its own
    if args is None:
        return None
    if files is not None:
        try:
            filejobs.check(args["job"], list(files), {k: v for k, v in args.items() if k != "job"})
        except filejobs.JobError:
            return None  # the files at hand cannot feed this job: nothing is started on a guess
    if _FJ_CONTENT.search(t):
        return Intent("file_job", None, keep_web=False)  # « résume ce PDF et convertis-le en JPG »: offered only
    return Intent("file_job", args, keep_web=False)


def file_job_hint(text: str, lang: str = "fr", tiers=None) -> Intent | None:
    """``file_job`` read against the groups of files a request can mean, the likeliest first (tools/actions.job_tiers:
    what Bird delivered last, the files the message brings, the attachments, everything): « convertis-le en PDF »
    right after Bird made a document is that document, whatever else the conversation holds. The first group that
    gives a job wins; a job only offered (a content task with it) stays offered."""
    offered = None
    for names in tiers or [[]]:
        hit = file_job(text, lang, list(names))
        if hit is not None and hit.args:
            return hit
        offered = offered or hit
    return offered


_FJ_NO_FILE = re.compile(r"\b(?:converti\w*|transform\w*|convert\w*)\b[^.?!\n\d]{0,40}?\b(?:en|au\s+format|to|into|as)"
                         r"\s+(?:un\s+|une\s+|a\s+|an\s+)?\.?(?:jpe?g|png|webp|pdf)\b", re.I)  # fmt: skip
FILE_JOB_NO_FILE = {
    "fr": "\n\n(Note de Bird : aucun fichier n'est joint à cette conversation. Bird convertit, fusionne, allège et "
          "redimensionne les fichiers qu'on lui joint (images, PDF, tableaux, documents). Si la demande porte sur un "
          "fichier, demande en une phrase de le joindre ; ne dis pas que tu ne peux pas le faire.)",
    "en": "\n\n(Bird's note: no file is attached to this conversation. Bird converts, merges, shrinks and resizes the "
          "files attached to it (pictures, PDFs, tables, documents). If the request is about a file, ask in one "
          "sentence to attach it; do not say you cannot do it.)",
}


def file_job_without_file(text: str, lang: str = "fr") -> bool:
    """The words ask for a job on a file while the conversation holds none (« convertis en png », « fusionne ces
    deux PDF »): a hint for a note that has the model ask for the file (live 09/12/2026: « je n'ai accès à aucun
    outil externe »). Never a how-to, the chat's own text, a content task or something to write."""
    t = " ".join(unicodedata.normalize("NFC", text or "").replace("’", "'").split())
    if not t or len(t) > 200 or any(p.search(t) for p in (_FJ_HOWTO, _FJ_CHAT, _FJ_WRITE, _FJ_INDEF, _FJ_CONTENT)):
        return False
    hit = file_job(t, lang, None)
    return bool(hit is not None and hit.args) or bool(_FJ_NO_FILE.search(t))


def file_job_only(text: str) -> bool:
    """The words ask for the job alone: no task on the document's content comes with it (read_file stays away)."""
    return not _FJ_CONTENT.search(text or "")


def file_job_veto(text: str) -> str:
    """'' or why the router's file_job is dropped on these words: the known false triggers, never what
    ``file_job`` itself reads in them."""
    t = " ".join((text or "").replace("’", "'").split())
    if file_job(t) is not None:
        return ""
    if _FJ_HOWTO.search(_POLITE.sub(" ", t)) or _FJ_INDEF.search(t) or _FJ_WRITE.search(t):
        return "a how-to or something to write, not a job on their files"
    if _FJ_CHAT.search(t):
        return "the chat's own text, not a file"
    if _FJ_CONTENT.search(t):
        return "a task on the document's content"
    return ""


def file_job_ground(args: dict, text: str) -> str:
    """'' when the job's numbers (pages, dpi, max_side) are the user's, else why not: a small model must not make
    up which pages to keep."""
    if args.get("job") == "pdf_to_pptx" and deck_conversion(text) != "pdf_to_pptx":
        return "a visual PDF copy was not requested"
    own = file_job(text)
    mine = (own.args or {}) if own is not None else {}
    said = set(re.findall(r"\d+", text or ""))
    for key in ("pages", "dpi", "max_side"):
        if key not in args or str(args[key]) == str(mine.get(key)):
            continue
        if not set(re.findall(r"\d+", str(args[key]))) <= said:
            return f"{key} not in the user's words"
    return ""


# ---------------------------------------------------------------- all together


def detect(text: str, attached: bool = False, lang: str = "fr") -> list[Intent]:
    """At most two intents, the prefilled one first. ``text`` = the user's own words (never attachment text)."""
    from birds.harness.router import own_words

    # « réponds à ce message : « tu viens à Nantes vendredi ? il va pleuvoir » »: the handed-over text is content to
    # work on or to send, never a request; only the user's own instruction starts a widget
    own = own_words(text)
    return _detect(text if own is None else own, attached, lang)


def _makes_web_page(text: str) -> bool:
    from birds.canvas import intents as canvas_intents

    return canvas_intents.ask(text) == "code"


def _detect(text: str, attached: bool, lang: str) -> list[Intent]:
    out: list[Intent] = []
    c = company(text, lang)
    p = places(text, lang)
    if p and _makes_web_page(text):
        # « Crée un mini-site vitrine pour ma boulangerie à Lyon »: a page to build, not places to look up (the
        # starter « Site & mini-app », 28/11/2026): a known false trigger, guarded here
        p = None
    f = fx(text, lang)
    w = weather(text, lang)
    if attached and p:  # never an automatic lookup next to a document; find_places then only accepts the user's
        p = Intent("find_places", None)  # own words as query (tools/places.py), never an address read in the file
    if c and c.args:  # the register's address is authoritative: company wins the prefill, places is offered
        out.append(c)
        if p:
            out.append(Intent("find_places", None, keep_web=True))
    elif f and f.args:
        out.append(f)
    elif w and w.args:  # « météo à la gare de Lyon »: the forecast, not a map
        out.append(w)
    elif p and p.args:
        out.append(p)
        if c or w:
            out.append(c or w)
    else:
        out += [i for i in (w, p, c, f) if i]
    return out[:2]


# ---------------------------------------------------------------- a chart of public data asked INTO a deliverable
# « insère une courbe du bitcoin dans ce document » (owner report 09/12/2026): the word « document » made every data
# parser read a piece of writing about the market, so no tool was hinted and the model wrote « ce contenu n'est pas
# dans la demande ». The deliverable is only WHERE the chart goes: what is asked is « une courbe du bitcoin », and
# the data parsers (finance_intents.quote, opendata_intents.statistics) read that. A hint like the others: the
# router decides, and a subject no data tool knows (« un graphique de nos ventes ») starts nothing.
_INS_VERB = (r"(?:ins[èée]r\w*|ajout\w*|rajout\w*|mets?|mettre|mettez|int[èée]gr\w*|place[rz]?|colle[rz]?|inclus|"
             r"inclure|incorpore[rz]?|insert|add|put|include|paste|place|embed)")  # fmt: skip
_INS_LEAD = (r"(?:ok|okay|oui|et|alors|maintenant|puis|ensuite|super|parfait|merci|please|now|and|then|great|"
             r"peux[- ]tu|tu peux|pourrais[- ]tu|pouvez[- ]vous|can you|could you|stp|svp)")  # fmt: skip
_INS_WHAT = (r"(?:graphiques?|graphes?|courbes?|diagrammes?|histogrammes?|charts?|graphs?|plots?|curves?|cours|"
             r"[ée]volution|historique|price\s+history|price\s+chart|history|trend)")  # fmt: skip
_INS_ARTIFACT = (r"(?:document|doc|rapport|note|dossier|compte[- ]rendu|pr[ée]sentation|deck|diaporama|diapos?|"
                 r"slides?|report|presentation|canevas|canvas)")  # fmt: skip
_INS_WHERE = re.compile(
    rf"\b(?:dans|[àa]|au|en|sur|into|in|to|inside)\s+(?:(?:le|la|ce|cette|mon|ma|notre|the|this|my|our)\s+)?"
    rf"{_INS_ARTIFACT}\b(?:\s+(?:ouverte?|en\s+cours|actuel(?:le)?|open|current))?", re.I)  # fmt: skip
_CHART_INSERTION = re.compile(
    rf"^\W*(?:{_INS_LEAD}[\s,!.]+){{0,3}}{_INS_VERB}(?:-(?:moi|y))?\s+(?:moi\s+|y\s+)?(?:aussi\s+|donc\s+|also\s+)?"
    rf"(?:un|une|le|la|des|les|a|an|the|l['’])\s*(?P<what>{_INS_WHAT})\s+(?P<rest>\S.*)$", re.I | re.S)  # fmt: skip


def chart_insertion(text: str, shown: bool = False) -> str | None:
    """« courbe du bitcoin » for « insère une courbe du bitcoin dans ce document »: what the chart shows, when the
    words ask to put a chart of something into a deliverable; None for anything else (« insère ce graphique dans le
    document »: the conversation's own chart, canvas/inserts.py; a question; several lines). ``shown``: a
    deliverable is open, so the words need not name it (« ajoute une courbe du bitcoin »)."""
    t = " ".join((text or "").replace("’", "'").split())
    if not t or len(t) > 200 or "?" in t.rstrip(" ?") or "\n" in (text or "").strip():
        return None
    m = _CHART_INSERTION.match(t)
    if not m or not (shown or _INS_WHERE.search(m.group("rest"))):
        return None
    rest = " ".join(_INS_WHERE.sub(" ", m.group("rest")).split()).strip(" .,;:!?")
    if not rest:
        return None
    return f"{m.group('what')} {rest}"
