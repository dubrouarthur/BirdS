"""One source of truth for Bird's modules: what the model router may decide, and how each decision is checked.

A *module* is something the harness can do for a request besides plain writing: a widget tool it calls itself
(weather, places, company register, currencies), a card it computes (world clock, calendar event, pictures, a
chart), or a hint about the trained tools (office files, research, data analysis). Each entry has a name, one
line in French and English, a tiny argument schema (flat: strings, a number, a short list of strings, an enum)
and a few examples. From it come:

- ``text(lang)``: the catalogue the router prompt shows the model (static, so it stays in the prefix cache; kept
  under 600 tokens, ``tests/test_router.py`` checks it);
- ``decision_schema()``: the JSON schema of a router decision, sent to vLLM as a structured-output constraint;
- ``check_args()``: validation of what the model wrote (types, enums, sizes); an invalid module is dropped.

Pure data and pure functions: no I/O, no model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# kind of execution, for the harness hook (router.Plan) and for the docs
PREFILL = "prefill"  # a tool the harness calls itself before the first generation (same path as a model call)
CARD = "card"  # a card the harness computes from the user's words, no tool (clock, event, pictures, chart)
HINT = "hint"  # no call: only steers which trained tools are offered (office files, research, data)

AGENT_MODES = ("off", "auto", "on")
# with a deliverable open in the canvas (a page, a document, a deck), the router also says what the message does to
# it: « edit » (a new version of it), « new » (another deliverable), « none » (a question, another task). Asked only
# then (the field is added to the schema and the turn names the deliverable): an ordinary turn is unchanged.
# « redo » (review 04/12/2026, « directive pay gap »): the user says the deliverable is about the wrong thing (« pas du
# tout, c'est X », « non, je parlais de… »): the same deliverable rebuilt as its next version, researched on the
# subject the correction names (office.subject / office.query), the rejected sources set aside
# « deliver » (live 10/12/2026, « Exporte-le en .docx » answered « aucun changement n'est nécessaire », no file): the
# message asks for the deliverable's FILE only (export, download, convert), nothing in it changes
CANVAS_CHOICES = ("edit", "new", "none", "redo", "deliver")
CANVAS_LINE = {
    "fr": ('Livrable ouvert : {what}. Ajoute "canvas" : "edit" si le message change CE livrable ou demande d\'y '
           "mettre le contenu d'un tour précédent (« ajoute une section sur … », « ok ajoute-le au site », « code ça "
           'et mets à jour le code »), "new" s\'il demande un autre livrable (autre type ou autre sujet), "none" '
           'pour une question ou une autre tâche, "redo" si le message dit que CE livrable porte sur le mauvais sujet ou '
           "se trompe de sens (« pas du tout, c'est … », « non, je parlais de … », « ce n'est pas le bon sujet ») : "
           "il est refait en nouvelle version, avec office.subject et office.query réécrits d'après la conversation et "
           'la correction, "deliver" si le message demande seulement le fichier de CE livrable (« exporte-le en .docx », '
           '« je veux le pptx », « télécharge-le ») sans rien y changer. Sur "edit", agent "off" sauf recherche '
           'approfondie demandée.'),
    "en": ('Open deliverable: {what}. Add "canvas": "edit" when the message changes THIS deliverable or asks to put '
           "an earlier turn's content into it (\"add a section about …\", \"ok put it in the site\", \"update the "
           'code with that"), "new" when it asks for another deliverable (another kind or subject), "none" for a '
           'question or another task, "redo" when the message says THIS deliverable is about the wrong subject or '
           "got the meaning wrong (\"no, I meant …\", \"not at all, it's about …\", \"wrong topic\"): it is rebuilt as a "
           "new version, with office.subject and office.query rewritten from the conversation and the correction; "
           '"deliver" when the message only asks for THIS deliverable\'s file ("export it as .docx", "give me the '
           'pptx", "download it") with nothing changed. On "edit", agent "off" unless a deep research is asked.'),
}  # fmt: skip
# the small modules of one « card » (birds.harness.modules.card): the harness builds it from the user's own data
# (or the run's sources), never from the model's text; no data, no card
CARD_KINDS = ("matrix", "proscons", "timeline", "figures", "tasks", "calc", "sources", "glossary")
MAX_MODULES = 2  # like intents.detect: at most one prefilled call plus one offered tool
MAX_STR = 80  # every string argument (a place, a company, a subject): longer is not a name, it is a paste


@dataclass(frozen=True)
class Arg:
    type: str  # "str" | "num" | "list" (list of short strings) | "enum"
    required: bool = False
    choices: tuple[str, ...] = ()  # enum values
    fr: str = ""
    en: str = ""
    max_items: int = 4  # list only
    soft: bool = False  # an optional detail: when invalid it is dropped, never the whole module


@dataclass(frozen=True)
class Module:
    name: str
    kind: str  # PREFILL | CARD | HINT
    family: str  # bench family it belongs to (router_eval, veto)
    fr: str
    en: str
    args: dict[str, Arg] = field(default_factory=dict)
    examples: tuple[tuple[str, dict], ...] = ()  # (user words, args); the first one is shown in the catalogue
    available: bool = True  # False: the module is described here but not offered (no executor in this build)


_DAY = Arg("str", fr="jour (demain, jeudi, 2026-12-03)", en="day (tomorrow, Thursday, 2026-12-03)")

MODULES: tuple[Module, ...] = (
    Module(
        "get_weather", PREFILL, "weather",
        "météo d'une ville (prévision, pluie, température)",
        "weather forecast for a town (rain, temperature)",
        {"place": Arg("str", True, fr="ville ou lieu", en="town or place"), "day": _DAY},
        (("météo à Lyon demain", {"place": "Lyon", "day": "demain"}),
         ("will it rain in Berlin on Friday?", {"place": "Berlin", "day": "Friday"}),
         ("il fait beau à Nice ?", {"place": "Nice"})),
    ),
    Module(
        "find_places", PREFILL, "maps",
        "carte : lieu, adresse, liste « a ; b » ou lieux d'un type près d'un endroit",
        "map: a place, an address, a list « a ; b », or places of a kind near somewhere",
        {"query": Arg("str", True, fr="lieu ou type (restaurant, pharmacie)", en="place or kind (restaurant)"),
         "near": Arg("str", fr="autour de", en="around"),
         "plan": Arg("enum", choices=("order", "distances"), fr="ordre de visite ou distances d'une liste",
                     en="visit order or distances of a list")},
        (("restaurants près de la gare de Lyon", {"query": "restaurant", "near": "gare de Lyon"}),
         ("où est la tour Eiffel ?", {"query": "tour Eiffel"}),
         ("coffee shops near Times Square", {"query": "cafe", "near": "Times Square"}),
         ("mets sur une carte : Louvre ; Musée d'Orsay ; Centre Pompidou",
          {"query": "Louvre ; Musée d'Orsay ; Centre Pompidou"}),
         ("dans quel ordre visiter Lyon, Grenoble et Annecy ?", {"query": "Lyon ; Grenoble ; Annecy", "plan": "order"})),
    ),
    Module(  # road routes (birds/harness/tools/opendata/route.py): the IGN route service, France only
        "route_travel", PREFILL, "maps",
        "durée et distance d'un trajet en France (voiture, à pied, vélo), tracé",
        "travel time and distance of a trip in France (car, on foot, bike), drawn",
        {"from": Arg("str", True, fr="départ", en="start"), "to": Arg("str", True, fr="arrivée", en="destination"),
         "mode": Arg("enum", choices=("car", "pedestrian", "bike"), fr="mode", en="mode")},
        (("combien de temps Paris-Lyon en voiture ?", {"from": "Paris", "to": "Lyon", "mode": "car"}),
         ("trajet à pied de la gare de Lyon au Louvre", {"from": "gare de Lyon", "to": "Louvre", "mode": "pedestrian"}),
         ("how long to cycle from Nantes to Saint-Nazaire?", {"from": "Nantes", "to": "Saint-Nazaire", "mode": "bike"}),
         ("distance entre Lyon et Grenoble", {"from": "Lyon", "to": "Grenoble"})),
    ),
    Module(  # identifiers (birds/harness/tools/opendata/identifier.py): exact checks, the register, VIES
        "check_identifier", PREFILL, "identifier",
        "vérifie un IBAN, SIREN/SIRET ou n° de TVA écrit (calcul exact, VIES)",
        "verifies a written IBAN, SIREN/SIRET or VAT number (exact check, VIES)",
        {"value": Arg("str", True, fr="l'identifiant tel qu'écrit", en="the identifier as written"),
         "kind": Arg("enum", choices=("iban", "siren", "siret", "vat"), fr="type", en="kind")},
        (("TVA FR89383474814 valide ?", {"value": "FR89383474814", "kind": "vat"}),
         ("vérifie cet IBAN : FR76 3000 6000 0112 3456 7890 189", {"value": "FR76 3000 6000 0112 3456 7890 189",
                                                                  "kind": "iban"}),
         ("le SIRET 383 474 814 00027 est-il valide ?", {"value": "383 474 814 00027", "kind": "siret"}),
         ("is the VAT number FR89383474814 valid?", {"value": "FR89383474814", "kind": "vat"})),
    ),
    Module(
        "station_traffic", PREFILL, "opendata",
        "fréquentation annuelle d’une gare SNCF", "annual SNCF station passenger traffic",
        {"station": Arg("str", True, fr="gare", en="station")},
        (("fréquentation gare de Nantes", {"station": "Nantes"}),
         ("annual passengers at Lyon Part-Dieu station", {"station": "Lyon Part-Dieu"})),
    ),
    Module(
        "groundwater_level", PREFILL, "opendata",
        "niveau récent des nappes en France", "recent groundwater levels in France",
        {"commune": Arg("str", True, fr="commune", en="commune")},
        (("niveau de la nappe phréatique à Lille", {"commune": "Lille"}),
         ("groundwater levels near Lyon", {"commune": "Lyon"})),
    ),
    Module(  # tap water (birds/harness/tools/opendata/water.py): the health agencies' checks via Hub'Eau
        "water_quality", PREFILL, "water",
        "qualité de l'eau du robinet par commune",
        "tap water quality of a French commune (health checks)",
        {"commune": Arg("str", True, fr="commune", en="commune")},
        (("l'eau du robinet est-elle potable à Lille ?", {"commune": "Lille"}),
         ("nitrates dans l'eau de Quimper", {"commune": "Quimper"}),
         ("tap water quality in Lyon", {"commune": "Lyon"})),
    ),
    Module(  # the electricity mix now (birds/harness/tools/opendata/energy.py): RTE éCO2mix, the greener slot
        "energy_now", PREFILL, "energy",
        "électricité en France maintenant (CO₂, mix), créneau plus vert",
        "French power now (CO₂, mix), greener slot",
        {"when": Arg("enum", True, ("next", "tonight", "today", "tomorrow"), fr="créneau", en="slot")},
        (("l'électricité est-elle verte en ce moment ?", {"when": "next"}),
         ("quand lancer ma machine à laver ce soir ?", {"when": "tonight"}),
         ("is French power low-carbon right now?", {"when": "next"})),
    ),
    Module(  # the air and the pollens at a place (birds/harness/tools/opendata/air.py): Open-Meteo, CAMS forecasts
        "air_quality", PREFILL, "air",
        "qualité de l'air et pollens d'un lieu (indice, prévision)",
        "air quality and pollens at a place (index, outlook)",
        {"place": Arg("str", True, fr="ville", en="town")},
        (("qualité de l'air à Lyon", {"place": "Lyon"}),
         ("pollens à Nantes cette semaine", {"place": "Nantes"}),
         ("air quality in Berlin today", {"place": "Berlin"})),
    ),
    Module(  # known risks of a French address or commune (birds/harness/tools/opendata/risks.py): Géorisques
        "natural_risks", PREFILL, "risks",
        "risques naturels et industriels d'une adresse ou commune française (Géorisques)",
        "natural and industrial risks of a French address or commune (Géorisques)",
        {"place": Arg("str", True, fr="adresse ou commune", en="address or commune")},
        (("risque d'inondation à Marseille", {"place": "Marseille"}),
         ("risques naturels au 20 avenue de Ségur 75007 Paris", {"place": "20 avenue de Ségur 75007 Paris"}),
         ("is Chamonix in a seismic zone?", {"place": "Chamonix"})),
    ),
    Module(  # energy labels (DPE) of a commune or postcode (birds/harness/tools/opendata/dpe.py): ADEME, aggregates only
        "energy_label", PREFILL, "dpe",
        "répartition des étiquettes énergie (DPE) d'une commune ou d'un code postal (ADEME)",
        "energy-label (DPE) spread of a French commune or postcode (ADEME)",
        {"place": Arg("str", True, fr="commune ou code postal", en="commune or postcode")},
        (("combien de passoires thermiques à Lille ?", {"place": "Lille"}),
         ("répartition des étiquettes énergie dans le 75011", {"place": "75011"}),
         ("energy labels in Roubaix", {"place": "Roubaix"})),
    ),
    Module(  # a named medicine's official record (birds/harness/tools/opendata/medicine.py): the public database
        "find_medicine", PREFILL, "medicine",
        "fiche officielle d'un médicament nommé (base publique) ; jamais un conseil ni une dose",
        "official record of a named medicine (French public database); never advice or a dose",
        {"name": Arg("str", True, fr="nom du médicament", en="medicine name")},
        (("le Doliprane 1000 mg est-il remboursé ?", {"name": "Doliprane 1000 mg"}),
         ("fiche du médicament Spasfon", {"name": "Spasfon"}),
         ("is Clamoxyl 1 g prescription-only?", {"name": "Clamoxyl 1 g"})),
    ),
    Module(  # fuel prices near a French place (birds/harness/tools/opendata/fuel.py): the government's instant feed
        "fuel_prices", PREFILL, "fuel",
        "carburant le moins cher à proximité en France (prix déclarés)",
        "cheapest fuel stations near a place in France, for one fuel (declared prices)",
        {"place": Arg("str", True, fr="commune, code postal ou adresse", en="commune, postcode or address"),
         "fuel": Arg("enum", choices=("gazole", "e10", "sp95", "sp98", "e85", "gplc"), fr="carburant", en="fuel", soft=True)},
        (("prix du gazole à Lyon", {"place": "Lyon", "fuel": "gazole"}),
         ("station la moins chère près de Nantes pour du SP95", {"place": "Nantes", "fuel": "sp95"}),
         ("cheapest E85 in 44000", {"place": "44000", "fuel": "e85"})),
    ),
    Module(  # the schools of a French commune or postcode (birds/harness/tools/opendata/schools.py): the directory
        "find_school", PREFILL, "schools",
        "écoles, collèges, lycées par commune ou code postal",
        "schools, collèges, lycées of a French commune or postcode (official directory)",
        {"place": Arg("str", True, fr="commune ou code postal", en="commune or postcode"),
         "kind": Arg("enum", choices=("ecole", "maternelle", "elementaire", "college", "lycee"), fr="type", en="kind", soft=True),
         "sector": Arg("enum", choices=("public", "prive"), fr="secteur", en="sector", soft=True)},
        (("les collèges de Roubaix", {"place": "Roubaix", "kind": "college"}),
         ("écoles maternelles à Annecy", {"place": "Annecy", "kind": "maternelle"}),
         ("public high schools in Brest", {"place": "Brest", "kind": "lycee", "sector": "public"})),
    ),
    Module(  # Bird's own facts (birds/harness/tools/opendata/about.py): the press kit, never Wikipedia or the web
        "about_bird", PREFILL, "about",
        "fiche officielle de Bird : qui t'a créé, Bird Models, Arthur Dubrou, contact presse",
        "Bird's official card: who made you, Bird Models, Arthur Dubrou, press contact",
        {"about": Arg("enum", True, ("bird", "company", "founder", "contact"), fr="sujet", en="subject")},
        (("qui t'a créé ?", {"about": "bird"}), ("qui est Arthur Dubrou ?", {"about": "founder"}),
         ("c'est quoi Bird AI ?", {"about": "company"}), ("who made you?", {"about": "bird"}),
         ("press contact for Bird", {"about": "contact"})),
    ),
    Module(  # « Vos droits et démarches » (birds/harness/tools/opendata/demarches.py): Service-Public.gouv.fr (DILA)
        "find_demarche", PREFILL, "demarches",
        "démarche ou droit en France : fiche Service-Public (étapes, cerfa)",
        "a procedure or a right in France: Service-Public fiche (steps, forms)",
        {"query": Arg("str", True, fr="le besoin, ses mots", en="the need, their words"),
         "situation": Arg("str", fr="sa situation (salarié, né à l'étranger)", en="their situation", soft=True)},
        (("congé paternité, je suis salarié", {"query": "congé paternité", "situation": "salarié"}),
         ("comment refaire ma carte d'identité ?", {"query": "refaire ma carte d'identité"}),
         ("how do I get a criminal record extract in France?", {"query": "criminal record extract"})),
    ),
    Module(
        "find_company", PREFILL, "company_fx",
        "fiche d'entreprise française (SIREN, dirigeants, adresse)",
        "French company record (register: SIREN, officers, address)",
        {"name": Arg("str", True, fr="nom, SIREN ou SIRET", en="name, SIREN or SIRET")},
        (("qui dirige Michelin ?", {"name": "Michelin"}), ("siren 552 100 554", {"name": "552100554"})),
    ),
    Module(
        "convert_currency", PREFILL, "company_fx",
        "conversion de devises au taux BCE du jour",
        "currency conversion at the ECB rate of the day",
        {"amount": Arg("num", fr="montant", en="amount"),
         "from": Arg("str", True, fr="code ISO (USD)", en="ISO code (USD)"),
         "to": Arg("str", True, fr="code ISO (EUR)", en="ISO code (EUR)")},
        (("1 200 dollars en euros", {"amount": 1200, "from": "USD", "to": "EUR"}),
         ("le taux euro/livre", {"from": "EUR", "to": "GBP"})),
    ),
    Module(
        "clock", CARD, "clock",
        "heure dans d'autres villes, décalage horaire, créneau commun",
        "time in other cities, time difference, common meeting slot",
        {"cities": Arg("list", True, fr="villes", en="cities"),
         "mode": Arg("enum", choices=("time", "offset", "slot"), fr="heure, décalage ou créneau",
                     en="time, offset or slot")},
        (("décalage horaire avec Tokyo", {"cities": ["Tokyo"], "mode": "offset"}),
         ("what time is it in Sydney?", {"cities": ["Sydney"], "mode": "time"}),
         ("créneau commun Paris Montréal Singapour", {"cities": ["Paris", "Montréal", "Singapour"], "mode": "slot"})),
    ),
    Module(
        "event", CARD, "events",
        "ajouter un rendez-vous daté à l'agenda (fiche .ics)",
        "add a dated meeting to the calendar (.ics card)",
        {},
        (("cale une réunion avec Paul jeudi à 14h", {}), ("schedule a meeting with John next Tuesday at 3pm", {})),
    ),
    Module(
        "make_chart", CARD, "charts",
        "graphique de chiffres, ou changer celui affiché (couleurs, type, tri)",
        "chart of figures, or a change to the one shown (colours, type, order)",
        {"type": Arg("enum", choices=("bar", "line", "pie"), fr="type", en="type")},
        (("ventes par trimestre : T1 120, T2 150", {"type": "bar"}),
         ("un camembert de la répartition des dépenses", {"type": "pie"}),
         ("la population de Paris depuis 2012", {"type": "line"})),
    ),
    Module(
        "images", CARD, "images",
        "photos d'un lieu, monument, animal, œuvre (web) ; « une image » seule : sujet de la demande précédente",
        "pictures of a place, landmark, animal or artwork (web); a bare « a picture »: the previous request's subject",
        {"subject": Arg("str", True, fr="sujet", en="subject")},
        (("montre-moi une photo de la tour Eiffel", {"subject": "tour Eiffel"}),
         ("show me a picture of a koala", {"subject": "koala"})),
    ),
    # ---- open data (birds/harness/tools/opendata): keyless public APIs, one card each, source and licence shown
    Module(
        "work_calendar", PREFILL, "opendata",
        "jours fériés, jours ouvrés (mois, ou jusqu'à until), date à N jours ouvrés, vacances scolaires (France, DOM, pays)",
        "public holidays, working days (a month, or up to until), date N working days later, French school holidays",
        {"period": Arg("str", True, fr="2027, 2027-05 ou 2027-04-20", en="2027, 2027-05 or 2027-04-20"),
         "zone": Arg("str", fr="zone ou pays (DE)", en="zone or country (DE)"),
         "add_days": Arg("num", fr="jours ouvrés à ajouter", en="working days to add"),
         "until": Arg("str", fr="date de fin : jours ouvrés entre deux dates", en="end date: working days between two dates"),
         "school": Arg("str", fr="vacances scolaires : A, B, C, Corse, DOM, académie",
                       en="school holidays: A, B, C, Corse, overseas, academy")},
        (("jours fériés de mai 2027", {"period": "2027-05"}),
         ("public holidays in Germany in 2027", {"period": "2027", "zone": "DE"}),
         ("J+30 ouvrés à partir du 2026-12-03", {"period": "2026-12-03", "add_days": 30}),
         ("jours ouvrés entre le 2027-03-03 et le 2027-04-17", {"period": "2027-03-03", "until": "2027-04-17"}),
         ("vacances de février zone B", {"period": "2027-02", "school": "B"}),
         ("vacances scolaires 2026-2027", {"period": "2026-2027", "school": "A, B, C"})),
    ),
    Module(
        "lookup_entity", PREFILL, "opendata",
        "fiche Wikipédia d'une personne, organisation, ville, lieu, espèce ou race (nom mal écrit : corrigé ; pas un "
        "terme à définir)",
        "Wikipedia card of a named person, organisation, town, landmark, species or breed (misspelt: corrected; not a "
        "term to define)",
        {"name": Arg("str", True, fr="nom propre", en="proper name")},
        (("c'est quoi Airbus ?", {"name": "Airbus"}), ("c'est qui marie curi ?", {"name": "Marie Curie"}),
         ("cest quoi un shiba inu", {"name": "Shiba Inu"}), ("what's a quokka?", {"name": "Quokka"}),
         ("tell me about the OECD", {"name": "OECD"}), ("who is albert einstien", {"name": "Albert Einstein"})),
    ),
    Module(
        "get_statistics", PREFILL, "opendata",
        "courbe officielle (Eurostat, Banque mondiale, Insee)",
        "official series as a chart (Eurostat, World Bank, INSEE)",
        {"indicator": Arg("enum", True, ("unemployment", "inflation", "gdp", "gdp_growth", "population",
                                         "birth_rate", "fertility", "electricity", "exports", "creations"), fr="indicateur", en="indicator"),
         "places": Arg("str", fr="pays ou communes, virgules", en="countries or French towns, commas"),
         "since": Arg("str", fr="année de départ", en="first year")},
        (("le chômage en France depuis 2010", {"indicator": "unemployment", "places": "France", "since": "2010"}),
         ("GDP of Japan since 2000", {"indicator": "gdp", "places": "Japan", "since": "2000"})),
    ),
    Module(
        "find_tenders", PREFILL, "opendata",
        "appels d'offres publics ouverts (BOAMP)",
        "open French public tenders (BOAMP)",
        {"query": Arg("str", True, fr="objet du marché", en="subject"),
         "where": Arg("str", fr="département ou région", en="département or region")},
        (("appels d'offres nettoyage de locaux dans le Nord", {"query": "nettoyage de locaux", "where": "Nord"}),),
    ),
    Module(
        "find_papers", PREFILL, "opendata",
        "publications scientifiques ou un DOI",
        "scholarly works or a DOI",
        {"query": Arg("str", True, fr="sujet ou DOI", en="topic or DOI"),
         "order": Arg("enum", choices=("relevance", "cited", "recent"), fr="ordre", en="order")},
        (("articles récents sur les batteries sodium-ion", {"query": "batteries sodium-ion", "order": "recent"}),
         ("vérifie le DOI 10.1038/nature14539", {"query": "10.1038/nature14539"})),
    ),
    Module(
        "find_commune", PREFILL, "opendata",
        "commune (code postal, Insee, population) ou adresse à normaliser",
        "French commune (postcode, INSEE code) or an address to normalise",
        {"name": Arg("str", True, fr="commune ou adresse", en="commune or address")},
        (("code postal de Roubaix", {"name": "Roubaix"}),
         ("normalise l'adresse 8 bd du port 95000 cergy", {"name": "8 bd du port 95000 cergy"})),
    ),
    # ---- markets (birds/harness/tools/opendata/finance.py): dated closes, quote card and history chart
    Module(
        "get_quote", PREFILL, "finance",
        "cours de bourse, crypto ou devise, historique, comparaison",
        "share, index, crypto or currency price, history, comparison",
        {"symbols": Arg("str", True, fr="1 à 3 noms", en="1 to 3 names"),
         "range": Arg("enum", choices=("1m", "6m", "1y", "5y"), fr="période", en="period")},
        (("compare LVMH et Hermès sur 1 an", {"symbols": "LVMH, Hermès", "range": "1y"}),
         ("cours du bitcoin", {"symbols": "bitcoin"}),
         ("le CAC 40 sur 5 ans", {"symbols": "CAC 40", "range": "5y"})),
    ),
    # ---- the morning brief (birds/harness/tools/opendata/brief.py): weather, sun, the day, headlines in one card
    Module(
        "get_brief", PREFILL, "brief",
        "brief du matin : météo, jour, titres (ville si nommée)",
        "morning brief: weather, the day, headlines (town if named)",
        {"day": Arg("enum", True, ("today", "tomorrow"), fr="jour", en="day"),
         "place": Arg("str", fr="ville", en="town"),
         "markets": Arg("enum", choices=("yes", "no"), fr="marchés", en="markets")},
        (("fais-moi mon brief du matin", {"day": "today"}),
         ("brief du jour à Nantes", {"day": "today", "place": "Nantes"}),
         ("my morning brief with the markets", {"day": "today", "markets": "yes"}),
         ("mon brief pour demain", {"day": "tomorrow"})),
    ),
    # ---- the scientific grapher (birds/harness/tools/opendata/plot.py): curves and their points computed by Bird
    Module(
        "plot_function", PREFILL, "plot",
        "tracer y=f(x), paramétrique, polaire r(θ) ; racines, extrema",
        "plot y=f(x), parametric, polar r(θ); roots, extrema",
        {"expr": Arg("str", True, fr="formules, « ; » entre elles", en="formulas, « ; » between"),
         "range": Arg("str", fr="intervalle", en="interval"),
         "scale": Arg("enum", choices=("linear", "logx", "logy", "loglog"), fr="axes", en="axes"),
         "derivative": Arg("enum", choices=("yes",), fr="dérivée", en="derivative"),
         "at": Arg("str", fr="valeur en un point", en="value at a point")},
        (("trace sin(x) et cos(x) entre -2π et 2π", {"expr": "sin(x) ; cos(x)", "range": "-2π:2π"}),
         ("courbe de x² - 4x + 3, où s'annule-t-elle ?", {"expr": "x^2 - 4x + 3"}),
         ("trace la cardioïde r = 1 + cos θ", {"expr": "r = 1 + cos θ"}),
         ("plot e^-x² with its derivative", {"expr": "e^-x^2", "derivative": "yes"})),
    ),
    # ---- Bird's drawings (birds/harness/tools/draw.py): the router decides THAT a drawing is wanted; the scene of
    # named shapes comes from its own composer call (like analysis/planner.py), so this line stays short
    Module(
        "draw_scene", PREFILL, "draw",
        "dessin simple : scène, dessin d'enfant, esquisse de logo, carte (ni photo ni chiffres)",
        "simple drawing: scene, child's drawing, logo sketch, card (no photo, no figures)",
        {"subject": Arg("str", True, fr="ce qu'il faut dessiner", en="what to draw"),
         "edit": Arg("enum", choices=("new", "change"), soft=True)},
        (("dessine-moi un mouton", {"subject": "un mouton"}),
         ("draw a house with a tree and a sun", {"subject": "a house with a tree and a sun"}),
         ("ajoute un soleil", {"subject": "un soleil", "edit": "change"})),
    ),
    # ---- Bird's diagrams (birds/harness/tools/diagram.py): the router decides THAT a diagram is wanted; the Mermaid
    # code comes from its own composer call and is read by the harness (birds/harness/diagram.py)
    Module(
        "make_diagram", PREFILL, "diagram",
        "schéma à tracer (jamais un graphique de chiffres)",
        "a diagram to draw (never a chart of figures)",
        {"subject": Arg("str", True, fr="le sujet", en="the subject"),
         "kind": Arg("enum", choices=("flowchart", "orgchart", "sequence", "gantt", "mindmap"), soft=True),
         "edit": Arg("enum", choices=("new", "change"), soft=True)},
        (("organigramme de l'équipe", {"subject": "l'équipe", "kind": "orgchart"}),
         ("diagramme de Gantt du lancement du site", {"subject": "lancement du site", "kind": "gantt"}),
         ("ajoute une étape de validation", {"subject": "une étape de validation", "edit": "change"})),
    ),
    # ---- QR codes (birds/harness/tools/qr.py): computed by Bird (segno), the values from the user's words only
    Module(
        "make_qr", PREFILL, "qr",
        "QR code à générer",
        "a QR code to make",
        {"kind": Arg("enum", True, choices=("url", "text", "wifi", "vcard", "epc")),
         "data": Arg("str", fr="lien ou texte", en="link or text", soft=True)},
        (("QR code vers bird.fr", {"kind": "url", "data": "bird.fr"}),
         ("un QR code pour notre Wi-Fi", {"kind": "wifi"})),
    ),
    # ---- MCP connectors (birds/harness/tools/connectors.py, docs/MCP.md): a card with « Connecter », never a
    # connection made by the model; add (by name or https address), remove, list the person's own connectors
    Module(
        "connect_mcp", PREFILL, "connectors",
        "ajouter, retirer ou lister ses connecteurs MCP",
        "add, remove or list one's MCP connectors",
        {"action": Arg("enum", True, choices=("add", "remove", "list")),
         "name": Arg("str", fr="nom ou adresse", en="name or address", soft=True)},
        (("ajoute le connecteur Notion", {"action": "add", "name": "Notion"}),
         ("retire Linear de mes connecteurs", {"action": "remove", "name": "Linear"})),
    ),
    # ---- recipes (birds/harness/tools/opendata/recipe.py): the schema.org/Recipe a web page publishes, as a card
    Module(
        "find_recipe", PREFILL, "recipes",
        "recette de cuisine du web en fiche (jamais recette fiscale, de projet)",
        "a cooking recipe from the web as a card (never revenue, a figure of speech)",
        {"query": Arg("str", True, fr="le plat", en="the dish"),
         "servings": Arg("num", fr="personnes", en="people", soft=True)},
        (("recette de la blanquette de veau", {"query": "blanquette de veau"}),
         ("comment faire des crêpes pour 6 ?", {"query": "crêpes", "servings": 6}),
         ("a recipe for banana bread", {"query": "banana bread"})),
    ),
    Module(
        "office", HINT, "office",
        "un fichier ou un brouillon : présentation, document (cours, CV, lettre), tableur, mail ; subject : sujet "
        "réel à rechercher, jamais ses données ni une fiction ; query : requête autonome, sans ambiguïté",
        "a file or a draft: slides, document (course, CV, letter), spreadsheet, email; subject: a real subject to "
        "research, never their own data nor fiction; query: a standalone, unambiguous search query",
        {"kind": Arg("enum", choices=("slides", "document", "sheet", "email"), fr="type", en="kind"),
         "subject": Arg("str", fr="sujet à rechercher", en="subject to research", soft=True),
         "query": Arg("str", fr="requête de recherche", en="search query", soft=True),
         "research": Arg("enum", choices=("entity", "topic", "none"), fr="recherche", en="research", soft=True)},
        (("fais un powerpoint sur Marie Curie", {"kind": "slides", "subject": "Marie Curie", "research": "entity"}),
         ("fais une présentation de 4 slides sur le télétravail", {"kind": "slides", "subject": "télétravail",
                                                                   "research": "topic"}),
         ("rédige un mail de relance pour la facture 2024-118", {"kind": "email"}),
         # a deliverable the person keeps (live 10/12/2026: written in the chat, never opened): a document
         ("rédige un cours sur les fractions avec exercices corrigés", {"kind": "document"}),
         ("fais-moi un CV : 5 ans de comptabilité, anglais courant", {"kind": "document"}),
         ("write the cover letter for this job", {"kind": "document"}),
         # Bird itself: the subject is Bird's own name, researched from its official card (RESEARCH_SOURCES)
         ("prépare une présentation sur Bird Models", {"kind": "slides", "subject": "Bird Models",
                                                       "research": "entity"}),
         ("write a document about Arthur Dubrou", {"kind": "document", "subject": "Arthur Dubrou",
                                                   "research": "entity"}),
         # colloquial, an acronym: the subject in the user's words, the query disambiguated (review 04/12/2026; the
         # owner's « directive pay gap » stays held out for the live eval, never an example)
         ("c koi le DMA fais un doc", {"kind": "document", "subject": "DMA",
                                       "query": "DMA Digital Markets Act règlement (UE) 2022/1925",
                                       "research": "topic"})),
    ),
    Module(
        "data_analysis", HINT, "data",
        "analyse d'un fichier de données joint (calculs, tableaux croisés)",
        "analysis of an attached data file (computations, pivots)",
        {},
        (("calcule la moyenne par région dans ce fichier", {}),),
        available=False,  # run_python is off by default; enabled by router.available_modules(cfg)
    ),
    Module(
        "card", CARD, "cards",
        "fiche faite de ses données (comparatif, frise, tâches, calcul exact, dates, calcul formel…)",
        "card made of their data (comparison, timeline, tasks, exact calculation, dates, computer algebra…)",
        {"kind": Arg("enum", True, choices=CARD_KINDS, fr="type", en="kind")},
        (("frise : 2019 création, 2022 export", {"kind": "timeline"}),
         ("mensualité d'un prêt de 200 000 € sur 20 ans à 3,5 %", {"kind": "calc"}),
         ("combien de jours entre le 3 mars et le 15 juin 2026 ?", {"kind": "calc"}),
         ("dérive x² sin(x)", {"kind": "calc"}),
         ("transforme en liste de tâches : appeler Paul, envoyer le devis, réserver la salle", {"kind": "tasks"}),
         ("pour et contre du télétravail : pour : moins de trajets ; contre : isolement", {"kind": "proscons"}),
         ("donne-moi les sources de ta réponse", {"kind": "sources"})),
    ),
    Module(
        "analyze_table", CARD, "data",
        "analyse calculée d'un tableau joint : regroupement, filtre, croisement, top, évolution, moyenne mobile, "
        "et son graphique",
        "computed analysis of an attached table: group-by, filter, pivot, top, change, moving average, and its chart",
        {"op": Arg("enum", True, choices=("aggregate", "compare", "corr", "describe"), fr="opération", en="operation"),
         "chart": Arg("enum", choices=("auto", "bar", "hbar", "line", "area", "scatter", "donut", "stacked", "combo",
                                       "heatmap"), fr="graphique", en="chart")},
        (("montant total par région", {"op": "aggregate", "chart": "bar"}),
         ("how did the amount change from 2024 to 2025?", {"op": "compare", "chart": "bar"}),
         ("corrélation entre prix et quantité", {"op": "corr", "chart": "scatter"})),
        # decided by its own planner call, with the table's columns as a schema (birds/harness/analysis/planner.py),
        # only when a table is attached: never in the router's catalogue
        available=False,
    ),
)  # fmt: skip

# ---- the user's workbook (birds/harness/workbook, docs/SPREADSHEET.md): decided by its own planner call, with the
# workbook's sheets, regions, headers and audit findings as the schema's enums, only when a tabular file is in the
# conversation; never in the router's catalogue (like analyze_table, which stays its plain-computation subset)
MODULES += (
    Module(
        "workbook", CARD, "data",
        "travail sur le classeur joint : requêtes, formules (expliquer, corriger, écrire), mise en forme, nettoyage, "
        "nouvelle version téléchargeable",
        "work on the attached workbook: queries, formulas (explain, fix, write), formatting, cleaning, a new "
        "downloadable version",
        {"intent": Arg("enum", True, choices=("query", "edit", "audit", "explain", "formula_help", "none"),
                       fr="intention", en="intent")},
        (("corrige les formules", {"intent": "edit"}),
         ("explique la formule de E9", {"intent": "explain"}),
         ("vérifie mon fichier", {"intent": "audit"}),
         ("which customers bought in both 2024 and 2025?", {"intent": "query"})),
        available=False,
    ),
)  # fmt: skip

# ---- « Mes comptes en 2 minutes » (birds/harness/analysis/ledger_*.py, docs/LEDGER.md): an attached FEC is read and
# computed by the harness (SIG by a versioned PCG mapping, bank by month, DSO / DPO, top tiers, debit = credit per
# journal); its own planner call chooses the turn's focus (ledger_planner.py), only when a FEC is attached: never in
# the router's catalogue. Training records: birds/synth/ledger_examples.py (work_v2, sub-family ``ledger``);
# cases: scripts/ledger_eval.py.
MODULES += (
    Module(
        "ledger", CARD, "data",
        "bilan express d'un FEC joint : SIG, trésorerie du 512, DSO/DPO, top clients et fournisseurs, équilibre "
        "des journaux, comparaison N-1, export .xlsx, diapos",
        "express review of an attached FEC (French ledger): intermediate balances, bank by month, DSO/DPO, top "
        "customers and suppliers, journals in balance, N-1, .xlsx export, slides",
        {"intent": Arg("enum", True, choices=("overview", "sig", "cash", "tiers", "balance", "compare", "export",
                                              "slides", "none"), fr="intention", en="intent")},
        (("analyse mes comptes", {"intent": "overview"}),
         ("quel est mon EBE ?", {"intent": "sig"}),
         ("comment évolue ma trésorerie ?", {"intent": "cash"}),
         ("who are my biggest customers?", {"intent": "tiers"}),
         ("est-ce que mon FEC est équilibré ?", {"intent": "balance"}),
         ("exporte en Excel avec les formules", {"intent": "export"})),
        available=False,
    ),
)  # fmt: skip

# ---- personal recall (birds/harness/tools/recall.py, docs/PERSONALIZATION.md § Rappel): the person's OWN synced
# exchanges, deliverables, past cards and memory notes. Described here, offered only when the turn carries that
# person's recall (router.available_names): an ordinary turn's catalogue is unchanged.
RECALL_MODULES = ("recall", "open_deliverable", "memory_lookup", "memory_forget")
MODULES += (
    Module(
        "recall", PREFILL, "recall",
        "retrouver dans SES échanges passés avec Bird (ce qu'on a dit, un livrable, une carte)",
        "find in THEIR past exchanges with Bird (what was said, a deliverable, a card)",
        {"query": Arg("str", True, fr="sujet à retrouver", en="subject to find"),
         "kind": Arg("enum", choices=("all", "conversation", "deliverable", "result"), fr="quoi", en="what",
                     soft=True)},
        (("qu'est-ce qu'on avait dit sur le budget 2027 ?", {"query": "budget 2027"}),
         ("find our conversation about the onboarding plan", {"query": "onboarding plan"}),
         ("retrouve la météo que tu m'avais donnée pour Lyon", {"query": "météo Lyon", "kind": "result"})),
        available=False,
    ),
    Module(
        "open_deliverable", PREFILL, "recall",
        "rouvrir un livrable fait avant (présentation, document, mail)",
        "reopen a deliverable made before (deck, document, mail)",
        {"query": Arg("str", True, fr="sujet ou titre", en="subject or title")},
        (("rouvre ma présentation sur le Q3", {"query": "Q3"}),
         ("open my deck about remote work again", {"query": "remote work"})),
        available=False,
    ),
    Module(
        "memory_lookup", PREFILL, "recall",
        "ce que Bird retient de la personne (ses repères)",
        "what Bird remembers about the user (their notes)",
        {"query": Arg("str", fr="sujet, vide pour tout", en="subject, empty for all", soft=True)},
        (("qu'est-ce que tu sais de moi ?", {}), ("what do you remember about my job?", {"query": "job"})),
        available=False,
    ),
    Module(
        "memory_forget", PREFILL, "recall",
        "oublier un repère sur la personne (confirmation affichée)",
        "forget a note about the user (confirmation shown)",
        {"query": Arg("str", True, fr="ce qu'il faut oublier", en="what to forget")},
        (("oublie que je travaille chez SFR", {"query": "je travaille chez SFR"}),
         ("forget that I work at Acme", {"query": "I work at Acme"})),
        available=False,
    ),
)  # fmt: skip

# ---- the notepad (birds/harness/tools/notes.py, owner 11/12/2026): a few named notes the MODEL keeps across the
# steps and turns of a conversation or project. Described here for the catalogue and the evaluations; never
# pre-called by the router (available=False): the tool joins a turn as a native function (extras) when the page
# sent the conversation's notepad (birds/web/notes_web.bind; never in a temporary chat), and the model alone decides
# to call it. When to use it: long work in several steps, decisions, things to remember for the next turn.
NOTES_MODULES = ("notes",)
MODULES += (
    Module(
        "notes", HINT, "notes",
        "bloc-notes de la conversation : garder un plan, des décisions, ce qu'il faudra se rappeler au tour suivant",
        "the conversation's notepad: keep a plan, decisions, what to remember at the next turn",
        {"command": Arg("enum", True, choices=("view", "write", "append", "replace", "delete"), fr="action",
                        en="action"),
         "name": Arg("str", fr="nom court de la note (plan, decisions, todo)", en="the note's short name (plan, "
                     "decisions, todo)", soft=True)},
        (("note que le client veut une page par service, on continue demain", {"command": "append",
                                                                                 "name": "decisions"}),
         ("where were we on the migration plan?", {"command": "view", "name": "plan"}),
         ("retiens que la palette est bleu nuit et sable", {"command": "append", "name": "decisions"})),
        available=False,
    ),
)  # fmt: skip

# ---- knowledge bases (birds/harness/tools/knowledge.py, docs/KNOWLEDGE.md): the person's own documents, indexed on
# their device. Described here, offered only when the turn carries a base (router.available_names).
KNOWLEDGE_MODULES = ("search_knowledge",)
MODULES += (
    Module(
        "search_knowledge", PREFILL, "knowledge",
        "chercher dans SES documents joints (base de connaissances : règlement, contrat, rapport, tableur)",
        "search THEIR attached documents (knowledge base: rules, contract, report, spreadsheet)",
        {"query": Arg("str", True, fr="ce qu'il faut trouver, avec les mots des documents",
                      en="what to find, in the documents' words"),
         "base": Arg("str", fr="nom d'une base, vide pour toutes", en="one base's name, empty for all", soft=True)},
        (("combien de jours de télétravail sont autorisés ?", {"query": "télétravail jours par semaine"}),
         ("what is the notice period in the handbook?", {"query": "notice period"})),
        available=False,
    ),
)  # fmt: skip

# ---- a table compiled from public sources (birds/harness/compile_table.py, owner report 04/12/2026): « fais pour
# tous les episodes » after a sourced answer on a TV show's audiences. The team searches per row (episode, date, item),
# reads the pages and keeps each row with its quote and source; a cell not found says so. The subject is the
# conversation's (grounded in the user's words or the previous turn's server memo, router.ground), never invented.
MODULES += (
    Module(
        "compile_table", HINT, "compile",
        "tableau de données publiques, une ligne par épisode, date ou élément",
        "a table of public data, one row per episode, date or item",
        {"subject": Arg("str", True, fr="sujet à chercher", en="subject to search"),
         "rows": Arg("enum", choices=("episode", "date", "item"), fr="lignes", en="rows", soft=True)},
        (("audiences de chaque épisode de Star Academy", {"subject": "audiences Star Academy", "rows": "episode"}),
         ("prix du gazole mois par mois en 2025", {"subject": "prix du gazole 2025", "rows": "date"}),
         ("results of every Ligue 1 matchday this season", {"subject": "Ligue 1 results", "rows": "date"})),
    ),
)  # fmt: skip

# ---- file jobs on Bird's remote computer (birds/harness/filejobs.py, docs/RUNNER.md): vetted programs on the files
# of the conversation. Described here, offered only when Bird Runner is configured AND a file is at hand
# (router.available_names): an ordinary turn's catalogue is unchanged. The job names and choices are those of
# birds/filejob_schemas.py (tests/test_file_job.py checks them against filejobs.JOBS).
from birds.filejob_schemas import FORMATS as _FJ_FORMATS  # noqa: E402
from birds.filejob_schemas import JOB_NAMES as _FJ_JOBS  # noqa: E402
from birds.filejob_schemas import QUALITIES as _FJ_QUALITIES  # noqa: E402

MODULES += (
    Module(
        "file_job", PREFILL, "files",
        "convertir, fusionner, découper, alléger ou zipper les fichiers joints (jamais les lire, résumer, traduire)",
        "convert, merge, split, shrink or zip the attached files (never read, summarise or translate them)",
        {"job": Arg("enum", True, choices=tuple(_FJ_JOBS), fr="tâche", en="job"),
         "format": Arg("enum", choices=tuple(_FJ_FORMATS), fr="format de sortie", en="output format", soft=True),
         "pages": Arg("str", fr="pages à garder (2-4)", en="pages to keep (2-4)", soft=True),
         "dpi": Arg("num", fr="résolution", en="resolution", soft=True),
         "max_side": Arg("num", fr="plus grand côté en px", en="longest side in px", soft=True),
         "quality": Arg("enum", choices=tuple(_FJ_QUALITIES), fr="qualité", en="quality", soft=True)},
        (("convertis ce PDF en JPG", {"job": "pdf_to_images", "format": "jpg"}),
         ("convertis ce PDF en PowerPoint à l'identique", {"job": "pdf_to_pptx"}),
         ("convert this PDF to PPTX without changing the layout", {"job": "pdf_to_pptx"}),
         ("fusionne ces deux PDF", {"job": "merge_pdf"}),
         ("extrais les pages 2 à 4", {"job": "split_pdf", "pages": "2-4"}),
         ("convertis ce CSV en Excel", {"job": "convert_table", "format": "xlsx"}),
         ("mets ces images dans un PDF", {"job": "images_to_pdf"}),
         ("réduis cette photo à 800 px en WebP", {"job": "convert_image", "format": "webp", "max_side": 800}),
         ("fais un zip de ces fichiers", {"job": "zip_files"}),
         ("convertis ce document Word en PDF", {"job": "office_to_pdf"}),
         ("compresse ce PDF au maximum", {"job": "compress_pdf", "quality": "screen"}),
         ("turn this PDF into PNG images", {"job": "pdf_to_images", "format": "png"}),
         ("merge these PDFs", {"job": "merge_pdf"}),
         ("convert this spreadsheet to CSV", {"job": "convert_table", "format": "csv"})),
        available=False,
    ),
    # Python on Bird's remote computer (run_python, docs/RUNNER.md « Environnement de code »): a HINT, never a call
    # the harness makes. Chosen by the router, the computer stays on the turn even where a module or a card also
    # answers (turnchecks.native_first), and a pasted program gets the « run it, fix it, run it again » note. Offered
    # only when Python can run (router.available_names: python_on).
    Module(
        "run_code", HINT, "data",
        "exécuter du Python sur l'ordinateur de Bird : simulation, calcul sur mesure, figure, ou programme collé à "
        "tester ou corriger (le lancer, lire l'erreur, le corriger)",
        "run Python on Bird's computer: a simulation, a custom computation, a figure, or a pasted program to test or "
        "fix (run it, read the error, fix it)",
        {},
        (("simule 10 000 lancers de deux dés et donne la répartition des sommes", {}),
         ("mon programme Python renvoie une erreur, corrige-le et vérifie qu'il marche", {}),
         ("plot a histogram of 1,000 normal samples with seaborn", {})),
        available=False,
    ),
    # the console of Bird's remote computer (run_command, docs/RUNNER.md): a HINT, never a call the harness makes.
    # Chosen by the router, it puts run_command on the table for this turn; the model then writes the commands.
    # Offered only when Bird Runner is configured (router.available_names).
    Module(
        "console", HINT, "files",
        "travailler dans la console de l'ordinateur de Bird : ouvrir une archive, inspecter un fichier ou une base, "
        "lancer une commande nommée, construire et tester un petit projet (compiler, lancer les tests, essayer un "
        "serveur local) (jamais pour ce qu'un autre module fait déjà)",
        "work in the console of Bird's computer: open an archive, inspect a file or a database, run a named command, "
        "build and test a small project (compile, run the tests, try a local server) (never for what another module "
        "already does)",
        {},
        (("dézippe cette archive et montre-moi ce qu'elle contient", {}),
         ("lance `wc -l` sur ce fichier", {}),
         ("quelles tables contient cette base SQLite ?", {}),
         ("crée un petit projet Node, installe ses dépendances et lance ses tests", {}),
         ("unzip this archive and list what is inside", {})),
        available=False,
    ),
)  # fmt: skip

# ---- the look at a site (birds/harness/tools/site.py, docs/LOOK_AT_SITE.md): « inspire-toi de ce site ». A PREFILL:
# chosen by the router with the site the user named, the harness opens it (its server, the egress guard; Bird
# Runner's offline browser) before the model writes; the tool stays offered so the model may look at a second one.
# Offered only to a model that writes its pages freely (Bird 35B), with the page tools allowed
# (router.available_names): Bird S 4B's catalogue is unchanged.
SITE_URL_MAX = 300  # the address of a page (a module string is otherwise MAX_STR)
MODULES += (
    Module(
        "look_at_site", PREFILL, "site",
        "regarder un site web public que l'utilisateur nomme pour s'en inspirer (couleurs, polices, mise en page, "
        "composants) : « inspire-toi de … », « dans le style de … », « compare ma page à … » ; jamais pour en lire "
        "le contenu",
        "look at a public website the user names to draw inspiration from it (colours, fonts, layout, components): "
        "\"inspired by …\", \"in the style of …\", \"compare my page with …\"; never to read its content",
        {"url": Arg("str", True, fr="adresse du site, telle qu'écrite", en="the site's address, as written"),
         "what": Arg("str", fr="ce qu'il faut regarder (couleurs, en-tête…)", en="what to look at (colours, header…)",
                     soft=True)},
        (("fais-moi une page d'accueil inspirée de stripe.com", {"url": "stripe.com"}),
         ("inspire-toi de https://www.notion.so pour le design de mon site", {"url": "https://www.notion.so"}),
         ("reprends les couleurs de linear.app pour ma landing page", {"url": "linear.app", "what": "couleurs"}),
         ("make my portfolio look like vercel.com", {"url": "vercel.com"}),
         ("compare le design de ma page avec celui de apple.com/fr", {"url": "apple.com/fr"})),
        available=False,
    ),
)  # fmt: skip

# ---- image generation (birds/harness/tools/image.py, docs/IMAGES.md): a picture made by an image model. A PREFILL:
# the router chooses it and writes the description (the user's words, completed: subject, style, light), the harness
# asks the image endpoint. Offered only where an image endpoint is configured (router.available_names): a deployment
# without one keeps its catalogue byte for byte.
IMAGE_PROMPT_MAX = 600  # a description, not a name (a module string is otherwise MAX_STR)
MODULES += (
    Module(
        "generate_image", PREFILL, "image",
        "image à CRÉER par IA (photo, illustration, visuel, affiche) : « génère / crée / imagine une image de … » ; "
        "prompt = la description complète ; jamais pour trouver une photo existante (images), un graphique, un "
        "schéma ni un dessin simple « dessine … » (draw_scene) ; edit change = retouche de l'image affichée",
        "a picture to CREATE with AI (photo, illustration, visual, poster): \"generate / create / imagine a picture "
        "of …\"; prompt = the full description; never to find an existing photo (images), a chart, a diagram or a "
        "simple drawing \"draw …\" (draw_scene); edit change = a retouch of the picture shown",
        {"prompt": Arg("str", True, fr="description complète de l'image", en="full description of the picture"),
         "aspect": Arg("enum", choices=("square", "landscape", "portrait", "wide", "tall"), soft=True),
         "edit": Arg("enum", choices=("new", "change"), soft=True)},
        (("génère une image d'un chat astronaute", {"prompt": "un chat astronaute flottant dans l'espace, la Terre "
                                                              "en arrière-plan, photo réaliste"}),
         ("crée une illustration à l'aquarelle d'un phare breton au format paysage",
          {"prompt": "un phare breton sur une côte rocheuse, aquarelle douce", "aspect": "landscape"}),
         ("generate a picture of a red bicycle in the rain", {"prompt": "a red bicycle in the rain on a city street, "
                                                                        "moody photo"}),
         ("plus réaliste, au coucher du soleil", {"prompt": "un chat astronaute flottant dans l'espace, photo très "
                                                            "réaliste, lumière de coucher de soleil",
                                                  "edit": "change"})),
        available=False,
    ),
)  # fmt: skip

BY_NAME = {m.name: m for m in MODULES}

# research before writing (birds/harness/grounding.py): the tools a deck or a document's research may call, by the
# kind of subject the model named (office.subject / office.research). « own »: the subject IS Bird (Bird Models,
# Bird S 4B, Arthur Dubrou: about_intents.research_subject), researched from Bird's official card, never the web.
RESEARCH_SOURCES = {"entity": ("lookup_entity", "web_search", "read_page"), "topic": ("web_search", "read_page"),
                    "own": ("about_bird",)}  # fmt: skip
FAMILIES = sorted({m.family for m in MODULES})

_HEAD = {
    "fr": (
        "Tu es le routeur de Bird : choisis les modules utiles au message, ou aucun. Réponds par UNE ligne "
        'JSON : {"modules":[{"tool":"…","args":{…}}],"agent":"off|auto|on","needs_web":true|false}. '
        "Un module seulement si l'utilisateur le demande vraiment (« météo des marchés », « charte "
        "graphique », « où en est le projet », « image de marque » : aucun) ; arguments copiés de ses mots ; "
        'au plus 2 modules ; sinon {"modules":[]}. agent "on" pour une étude, un dossier ou un livrable sourcé '
        'en plusieurs étapes, "off" pour une question simple, sinon "auto". needs_web : le message demande des faits '
        "récents ou extérieurs vérifiables (sujet réel, dates, chiffres, actualité). Les indices (règles fixes) peuvent se tromper.\nModules :"
    ),
    "en": (
        "You are Bird's router: pick the modules useful to the message, or none. Answer with ONE JSON line: "
        '{"modules":[{"tool":"…","args":{…}}],"agent":"off|auto|on","needs_web":true|false}. '
        'Rules: a module only if the user really asks for it ("sales forecast", "brand image", "where are we '
        'on the project": none); arguments copied from their words; at most 2 modules; otherwise '
        '{"modules":[]}. agent "on" for a study, a report or a sourced multi-step deliverable, "off" for a simple '
        'question, else "auto". needs_web: the message needs recent or outside facts that can be checked (a real '
        "subject, dates, figures, news). Hints (fixed rules) can be "
        "wrong.\nModules:"
    ),
}


def _sig(m: Module) -> str:
    parts = []
    for k, a in m.args.items():
        t = "|".join(a.choices) if a.type == "enum" else {"str": "", "num": "nombre", "list": "[…]"}[a.type]
        parts.append(k + ("*" if a.required else "") + (f"={t}" if t else ""))
    return f"{m.name}({', '.join(parts)})"


def _json(args: dict) -> str:
    import json

    return json.dumps(args, ensure_ascii=False, separators=(",", ":"))


def text(lang: str = "fr", names: set[str] | None = None) -> str:
    """The catalogue shown to the router: one line per available module, with one example. Static per language
    and per set of modules, so the router prompt shares its prefix across turns (vLLM prefix cache)."""
    lg = "en" if lang == "en" else "fr"
    lines = [_HEAD[lg]]
    for m in available(names):
        ex, args = m.examples[0]
        lines.append(f"- {_sig(m)}: {m.fr if lg == 'fr' else m.en}. «{ex}»→{_json(args)}")
    return "\n".join(lines)


def available(names: set[str] | None = None) -> list[Module]:
    """Modules offered to the router: ``names`` when given, else every module marked available."""
    return [m for m in MODULES if (m.name in names if names is not None else m.available)]


# ---------------------------------------------------------------- JSON schema of a decision (structured outputs)


def _arg_schema(a: Arg) -> dict:
    if a.type == "num":
        return {"type": "number"}
    if a.type == "enum":
        return {"type": "string", "enum": list(a.choices)}
    if a.type == "list":
        return {"type": "array", "items": {"type": "string", "maxLength": MAX_STR}, "minItems": 1,
                "maxItems": a.max_items}  # fmt: skip
    return {"type": "string", "minLength": 1, "maxLength": MAX_STR}


def module_schema(m: Module) -> dict:
    props = {k: _arg_schema(a) for k, a in m.args.items()}
    if m.name == "find_places":
        props["query"]["maxLength"] = 6000  # a list « a ; b ; … » of up to 25 places (check_args checks each)
    if m.name == "look_at_site":
        props["url"]["maxLength"] = SITE_URL_MAX
    if m.name == "generate_image":
        props["prompt"]["maxLength"] = IMAGE_PROMPT_MAX
    return {
        "type": "object",
        "properties": {
            "tool": {"type": "string", "enum": [m.name]},
            "args": {
                "type": "object",
                "properties": props,
                "required": [k for k, a in m.args.items() if a.required],
                "additionalProperties": False,
            },
        },
        "required": ["tool", "args"],
        "additionalProperties": False,
    }


def decision_schema(names: set[str] | None = None, canvas: bool = False) -> dict:
    """What the router must answer. Key order (modules, agent, needs_web[, canvas][, ask]) is the order the model
    writes them. ``canvas``: a deliverable is open, the router also says what the message does to it. ``ask``
    (optional): one clarifying question with 2-4 options, when the request misses what the work needs."""
    mods = available(names)
    items = {"anyOf": [module_schema(m) for m in mods]} if mods else {"type": "object"}
    props = {
        "modules": {"type": "array", "items": items, "maxItems": MAX_MODULES},
        "agent": {"type": "string", "enum": list(AGENT_MODES)},
        "needs_web": {"type": "boolean"},
    }
    if canvas:
        props["canvas"] = {"type": "string", "enum": list(CANVAS_CHOICES)}
    required = list(props)
    # optional, last: a clarifying question when ONE piece the work needs is missing (birds/harness/clarify.py);
    # the model decides, the harness checks it (clarify.parse, clarify.overasked)
    from birds.harness import clarify

    props["ask"] = clarify.schema()
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


# ---------------------------------------------------------------- validation of what the model wrote

_CODE = re.compile(r"^[A-Za-z]{3}$")
# the country or the colour a model adds to a currency's name: « yen japonais », « dollars américains »
_CUR_EXTRA = re.compile(r"\s+(?:japonais|japanese|am[ée]ricains?|us|des [ée]tats-unis|britanniques?|british|"
                        r"europ[ée]ens?|european|chinois|chinese)$", re.I)  # fmt: skip
_MONEY_MARK = re.compile(r"[€$£¥]|\b(?:[A-Z]{3}|euros?|dollars?|livres?|pounds?|yens?|francs?)\b", re.I)


def _amount(v: str) -> float | None:
    """A written amount with its currency mark or a thousands / decimal separator, as a number (``None``: not one)."""
    from birds.harness import intents

    return intents.parse_amount(_MONEY_MARK.sub(" ", v).strip())
_BAD_CHARS = re.compile(r"[\[\]{}<>|\\\n\r\t\"]")


def _clean_str(v) -> str | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = str(v)
    if not isinstance(v, str):
        return None
    if _BAD_CHARS.search(v):  # a line break or markup: a paste or an injection, never a name
        return None
    v = " ".join(v.split()).strip(" ?!.,;:'")
    if not v or len(v) > MAX_STR:
        return None
    return v


def check_args(name: str, args) -> tuple[dict | None, str]:
    """(clean args, '') or (None, why). Unknown keys are dropped; a wrong type, a missing required argument or an
    over-long string makes the whole module invalid (never guessed), except a ``soft`` detail, dropped alone."""
    m = BY_NAME.get(name)
    if m is None:
        return None, "unknown module"
    return _check(m, args)


def _check(m: Module, args) -> tuple[dict | None, str]:
    name = m.name
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return None, "args is not an object"
    out: dict = {}
    for k, a in m.args.items():
        if k not in args or args[k] in (None, "", []):
            if a.required:
                return None, f"missing {k}"
            continue
        v = args[k]
        if a.soft:  # an optional detail (office.subject): a bad value is dropped, the module stays
            sub = Module(name, m.kind, m.family, "", "", {k: Arg(a.type, choices=a.choices)}, ())
            got, _why = _check(sub, {k: v})
            if got:
                out.update(got)
            continue
        if a.type == "num":
            if isinstance(v, str):
                try:
                    v = float(v.replace(" ", "").replace(" ", "").replace(",", "."))
                except ValueError:
                    v = _amount(v)  # « 1 200 $ », « £50 », « 1,5k », « 1.200,50 »: what a small model copies
                    if v is None:
                        return None, f"{k} is not a number"
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 < v < 1e13):
                return None, f"{k} is not a positive number"
            out[k] = int(v) if float(v).is_integer() else float(v)
        elif a.type == "enum":
            v = str(v).strip().lower()
            if v not in a.choices:
                return None, f"{k} not in {a.choices}"
            out[k] = v
        elif a.type == "list":
            items = v if isinstance(v, list) else [v]
            clean = [c for c in (_clean_str(x) for x in items) if c]
            if not clean or len(clean) != len(items) or len(clean) > a.max_items:
                return None, f"{k} is not a short list of names"
            out[k] = clean
        elif name == "look_at_site" and k == "url":
            # an address, not a name: longer than MAX_STR, one token, no markup, a host with a dot
            s = str(v).strip().strip("<>«»\"' ") if isinstance(v, str) else ""
            host = s.split("://", 1)[-1].split("/", 1)[0]
            if not s or len(s) > SITE_URL_MAX or _BAD_CHARS.search(s) or " " in s or "." not in host:
                return None, f"{k} is not a web address"
            out[k] = s
        elif name == "generate_image" and k == "prompt":
            # a description: longer than MAX_STR, its own punctuation and quotes kept; never markup or a paste
            s = " ".join(v.split()) if isinstance(v, str) else ""
            if len(s) < 3 or len(s) > IMAGE_PROMPT_MAX or re.search(r"[\[\]{}<>|\\]", s):
                return None, f"{k} is not a description"
            out[k] = s
        elif name == "find_places" and k == "query" and isinstance(v, str) and ";" in v:
            # a list of places (« Louvre ; Musée d'Orsay ; … », up to 25): each item a short name, 6000 in all
            items = [_clean_str(x) for x in v.split(";")]
            if not 2 <= len(items) <= 25 or None in items or len(v) > 6000:
                return None, f"{k} is not a list of short names"
            out[k] = " ; ".join(items)
        else:
            c = _clean_str(v)
            if c is None:
                return None, f"{k} is not a short string"
            out[k] = c
    if name == "convert_currency":
        from birds.harness import intents

        for k in ("from", "to"):
            # always through the table: « yen » is three letters but not an ISO code (JPY), « XYZ » is no currency
            code = intents.currency_code(out[k]) or intents.currency_code(_CUR_EXTRA.sub("", out[k]))
            if not code:
                return None, f"{k} is not a currency"
            out[k] = code
        if out["from"] == out["to"]:
            return None, "same currency"
    return out, ""
