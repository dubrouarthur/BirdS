"""Schemas of the open-data tools (birds/harness/tools/opendata), appended to ``birds.tools.EXTRA_TOOLS``.

Like the other widget tools they are offered only when the harness routes them in (birds/harness/opendata_intents),
so an ordinary turn keeps the trained tool block byte for byte. Tiny and flat: at most 3 string/number arguments.
Pure data, no import from the harness (birds.tools imports this module).
"""

from __future__ import annotations


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


_S = {"type": "string"}

OPENDATA_SCHEMAS: list[dict] = [
    _fn(
        "work_calendar",
        "Public holidays and working days (France and its zones from calendrier.api.gouv.fr, other countries from "
        "Nager.Date): the holidays of a year or month with the number of working days, the weekday of a date, "
        "the date N working days after a date, or the working days between two dates (until). With school: the French school holidays (Ministry of Education) of "
        "zones A, B, C, Corsica, an overseas territory or an academy.",
        {
            "period": {
                **_S,
                "description": "A year (2027), a month (2027-05), a date (2027-04-20); with school also a school "
                "year (2026-2027) or « prochaines » for the next holidays.",
            },
            "zone": {
                **_S,
                "description": "Optional: metropole (default), alsace-moselle, a DOM, or a country, e.g. DE.",
            },
            "add_days": {"type": "number", "description": "Optional: working days to add to the date."},
            "until": {**_S, "description": "Optional: an end date (2027-04-17); counts the working days from the "
                      "period's date to it, both included."},
            "school": {
                **_S,
                "description": "Optional: school holidays of A, B, C (comma separated), Corse, a DOM or an academy "
                "(Rennes).",
            },
        },
        ["period"],
    ),
    _fn(
        "lookup_entity",
        "An entity card from Wikipedia and Wikidata: short summary, picture and key facts of a company, a country, "
        "a city, an organisation or a concept.",
        {"name": {**_S, "description": "What to look up, e.g. Airbus, Portugal."}},
        ["name"],
    ),
    _fn(
        "get_statistics",
        "Draw an official statistics series as a line chart (Eurostat, World Bank, INSEE): unemployment, inflation, "
        "GDP, GDP growth, population, electricity prices for businesses, exports, business start-ups.",
        {
            "indicator": {**_S, "description": "e.g. chômage, inflation, PIB, population, natalité, fécondité."},
            "places": {**_S, "description": "Countries or French communes, comma separated (default France)."},
            "since": {**_S, "description": "Optional: first year (2015) or a number of months (24m)."},
        },
        ["indicator"],
    ),
    _fn(
        "find_tenders",
        "Find open French public calls for tenders on the BOAMP by keywords, optionally in a département or region.",
        {
            "query": {**_S, "description": "Keywords of the contract, e.g. nettoyage de locaux."},
            "where": {**_S, "description": "Optional: département (59, Nord) or région (Bretagne)."},
            "days": {"type": "number", "description": "Optional: published within this many days (default 30)."},
        },
        ["query"],
    ),
    _fn(
        "find_papers",
        "Find scholarly works (OpenAlex) or check a DOI (Crossref): title, authors, year, venue, citations, link.",
        {
            "query": {**_S, "description": "Topic, title words or a DOI."},
            "order": {"type": "string", "enum": ["relevance", "cited", "recent"], "description": "Optional order."},
            "source": {"type": "string", "enum": ["openalex", "crossref"], "description": "Optional source."},
        },
        ["query"],
    ),
    _fn(
        "find_commune",
        "A French commune card (INSEE code, postal codes, population, département) or a French postal address "
        "normalised by the Base Adresse Nationale.",
        {"name": {**_S, "description": "A commune name (Roubaix) or a postal address."}},
        ["name"],
    ),
    _fn(
        "get_quote",
        "Last price, change and price history of a listed share, a stock index, a crypto-asset or a currency pair "
        "(shares: licensed market feed; crypto: CoinGecko; currencies: ECB reference rates), as a quote card and a "
        "line chart; up to 3 instruments compared rebased to 100. Dated closes, never real time.",
        {
            "symbols": {**_S, "description": "1 to 3 names or tickers, comma separated, e.g. LVMH, Hermès; CAC 40; "
                        "bitcoin; EUR/USD."},
            "range": {"type": "string", "enum": ["1m", "6m", "1y", "5y"], "description": "Optional period (6m)."},
            "currency": {"type": "string", "enum": ["EUR", "USD"], "description": "Optional: crypto prices in."},
        },
        ["symbols"],
    ),
    _fn(
        "route_travel",
        "Road route between two places in France (IGN Géoplateforme): travel time and distance by car, on foot or "
        "by bike (bike: an estimate), drawn on a map card.",
        {
            "from": {**_S, "description": "Start: a town, an address or a named place, e.g. Paris."},
            "to": {**_S, "description": "Destination, e.g. Lyon."},
            "mode": {"type": "string", "enum": ["car", "pedestrian", "bike"], "description": "Optional (car)."},
        },
        ["from", "to"],
    ),
]
# the scientific grapher (birds/harness/tools/opendata/plot.py): computed by the harness, no network, same plumbing
OPENDATA_SCHEMAS.append(
    _fn(
        "plot_function",
        "Draw curves as a scientific graph computed by Bird: functions y = f(x), parametric curves (x(t), y(t)) or "
        "polar curves r(θ), linear or log axes, with their roots, extrema, intersections, a value at a point and the "
        "derivative on request. Formulas use x, t or θ, + - * / ^, sin cos tan exp ln log sqrt abs, pi, e.",
        {
            "expr": {**_S, "description": "1 to 4 formulas separated by ;, e.g. sin(x) ; cos(x), r = 1 + cos θ, "
                     "x = cos t, y = sin t."},
            "range": {**_S, "description": "Optional interval of x, t or θ, e.g. -2π:2π."},
            "scale": {"type": "string", "enum": ["linear", "logx", "logy", "loglog"], "description": "Optional axes."},
            "derivative": {"type": "string", "enum": ["yes", "no"], "description": "Optional: draw f′ too."},
            "at": {**_S, "description": "Optional: a value of x (or t, θ) to evaluate, e.g. 2."},
        },
        ["expr"],
    )
)  # fmt: skip
# identifiers (birds/harness/tools/opendata/identifier.py): exact checks computed by the harness, VIES for VAT numbers
OPENDATA_SCHEMAS.append(
    _fn(
        "check_identifier",
        "Verify an identifier the user typed: an IBAN (country, length, mod 97 check, French bank and RIB key), a "
        "French SIREN or SIRET (Luhn key, then the official company register), or an EU VAT number (format, French "
        "key, then the European Commission's VIES register). Computed by Bird: never judge validity yourself.",
        {
            "value": {**_S, "description": "The identifier exactly as the user wrote it, e.g. "
                      "FR76 3000 6000 0112 3456 7890 189, 383 474 814 00027, FR89383474814."},
            "kind": {"type": "string", "enum": ["iban", "siren", "siret", "vat"], "description": "Optional."},
        },
        ["value"],
    )
)  # fmt: skip
OPENDATA_SCHEMAS.extend([
    _fn(
        "station_traffic",
        "Annual passenger traffic at one named French railway station (SNCF Gares & Connexions, fréquentation "
        "en gare). Latest published year, boardings and alightings. No timetables, forecast or live crowd data.",
        {"station": {**_S, "maxLength": 80, "description": "Station name as written, e.g. Lyon Part-Dieu."}},
        ["station"],
    ),
    _fn(
        "groundwater_level",
        "Recent groundwater levels near a French commune (nappes phréatiques, Hub'Eau / BRGM / ADES). "
        "Station and date, depth in metres relative to the station reference, elevation in m NGF when available. "
        "No drinking water, river levels, forecasts, flooding, addresses or historical series.",
        {"commune": {**_S, "maxLength": 80, "description": "French commune name, e.g. Lille."}},
        ["commune"],
    ),
])
# tap water (birds/harness/tools/opendata/water.py): the regional health agencies' sanitary checks, via Hub'Eau
OPENDATA_SCHEMAS.append(
    _fn(
        "water_quality",
        "The tap water of a French commune: the latest official sanitary check (regional health agency, via "
        "Hub'Eau): compliance with the quality limits and references, the agency's conclusion, nitrates, "
        "bacteria, pesticides, pH, hardness, and the samples of the last twelve months. Never judge it yourself.",
        {"commune": {**_S, "description": "A French commune, e.g. Lille, Quimper."}},
        ["commune"],
    )
)  # fmt: skip
# the air and the pollens (birds/harness/tools/opendata/air.py): Open-Meteo Air Quality API, CAMS forecasts
OPENDATA_SCHEMAS.append(
    _fn(
        "air_quality",
        "The outdoor air quality and the pollens at a place, now and for the next four days (Open-Meteo, CAMS / "
        "Copernicus forecasts): the European Air Quality Index and its band, PM2.5, PM10, NO2, ozone, and six "
        "pollens (Europe only). A modelled landmark: never medical advice, never indoor air.",
        {"place": {**_S, "description": "A town or place, e.g. Lyon, Berlin."}},
        ["place"],
    )
)  # fmt: skip
# known risks of a place (birds/harness/tools/opendata/risks.py): Géorisques' report « risques près de chez moi »
OPENDATA_SCHEMAS.append(
    _fn(
        "natural_risks",
        "The natural and technological risks known at a French address or in a French commune (Géorisques, "
        "Ministry for the Ecological Transition / BRGM): flood, groundwater, earthquake zone, clay shrink-swell, "
        "ground movement, radon, avalanche, wildfire, industrial sites, polluted soils…, each with its official "
        "status, and the link to the full report. Information only, not the regulatory risk statement; France "
        "only; never live alerts or news.",
        {"place": {**_S, "description": "A French address or commune, e.g. 20 avenue de Ségur 75007 Paris, "
                   "Roubaix."}},
        ["place"],
    )
)  # fmt: skip
# energy labels of a place (birds/harness/tools/opendata/dpe.py): ADEME's DPE open data, aggregates only
OPENDATA_SCHEMAS.append(
    _fn(
        "energy_label",
        "How the energy performance diagnostics (DPE) of existing dwellings spread over the labels A to G in a French "
        "commune or postcode (ADEME open data, diagnostics since July 2021): count and share per label, the share of "
        "labels F and G ('passoires énergétiques'), median energy use and emissions per m², period covered. "
        "Aggregates only: never the diagnostic of one address or dwelling; diagnosed dwellings only, France only.",
        {"place": {**_S, "description": "A French commune or a five-digit postcode, e.g. Roubaix, 75011. Never an "
                   "address."}},
        ["place"],
    )
)  # fmt: skip
# a medicine's official record (birds/harness/tools/opendata/medicine.py): the public medicines database, local
OPENDATA_SCHEMAS.append(
    _fn(
        "find_medicine",
        "The official reference record of a medicine sold in France, by its name (French public medicines database: "
        "ANSM, HAS, UNCAM): form and route, active substances and strengths, holder, marketing status, prescription "
        "conditions, reimbursement rate and price, generic group, HAS opinions (SMR/ASMR), ANSM safety notices, link "
        "to the official page. Reference information only, never medical advice: call it only when the user names a "
        "medicine; never to choose a treatment, a dose or a combination.",
        {"name": {**_S, "description": "The medicine's name as the user wrote it, with its strength and form when "
                  "given, e.g. Doliprane 1000 mg comprimé; or a CIS / CIP code."}},
        ["name"],
    )
)  # fmt: skip
# fuel prices near a place (birds/harness/tools/opendata/fuel.py): the government's instant feed of station prices
OPENDATA_SCHEMAS.append(
    _fn(
        "fuel_prices",
        "The cheapest fuel stations near a French commune, postcode or address (French government open data 'Prix des "
        "carburants', the prices the stations declare, refreshed every ten minutes): price per litre, the day each "
        "price was declared, address, distance. For 'prix du gazole à Lyon', 'station la moins chère près de Nantes "
        "pour du SP95'. France only, prices now: never a price history, a forecast, a national average or the cost "
        "of a trip.",
        {"place": {**_S, "description": "A French commune, a five-digit postcode or an address, e.g. Lyon, 44000."},
         "fuel": {"type": "string", "enum": ["gazole", "e10", "sp95", "sp98", "e85", "gplc"],
                  "description": "gazole (diesel), e10 (SP95-E10; also for plain 'essence' or 'sans plomb'), sp95, "
                  "sp98, e85 (superéthanol), gplc (GPL). Omit when the user names no fuel."}},
        ["place"],
    )
)  # fmt: skip
# the schools of a place (birds/harness/tools/opendata/schools.py): the Ministry of Education's directory
OPENDATA_SCHEMAS.append(
    _fn(
        "find_school",
        "The schools of a French commune or postcode (Ministry of Education open directory 'Annuaire de l'éducation'): "
        "nursery and primary schools, collèges, lycées, public or private, with name, address, telephone, website and "
        "the counts by type. For 'les collèges de Roubaix', 'écoles maternelles à Annecy', 'lycées publics à Brest'. "
        "A directory only: never a ranking, exam results, the catchment area of an address, school holidays "
        "(work_calendar) or higher education.",
        {"place": {**_S, "description": "A French commune or a five-digit postcode, e.g. Roubaix, 74000."},
         "kind": {"type": "string", "enum": ["ecole", "maternelle", "elementaire", "college", "lycee"],
                  "description": "ecole (nursery and primary schools), maternelle, elementaire, college, lycee. Omit "
                  "for every kind."},
         "sector": {"type": "string", "enum": ["public", "prive"], "description": "Only when the user asks for public "
                    "or private schools."}},
        ["place"],
    )
)  # fmt: skip
# the morning brief (birds/harness/tools/opendata/brief.py): weather, sun, the day, headlines, markets in one card
OPENDATA_SCHEMAS.append(
    _fn(
        "get_brief",
        "The user's morning brief in one card: the day's weather (MET Norway), sunrise and sunset, working day, next "
        "public holiday and school holidays, the latest headlines with their links (never summarised), EUR/USD. "
        "Without a town, the user's saved town or position is used, or the card asks for it: never guess one.",
        {
            "day": {"type": "string", "enum": ["today", "tomorrow"], "description": "today (default) or tomorrow."},
            "place": {**_S, "description": "Optional: the town the user named, e.g. Lyon."},
            "markets": {"type": "string", "enum": ["yes", "no"], "description": "Optional: markets shown or not."},
        },
        ["day"],
    )
)  # fmt: skip
# Bird's own public facts (birds/harness/tools/opendata/about.py): the press kit, local, no network
OPENDATA_SCHEMAS.append(
    _fn(
        "about_bird",
        "Bird's official facts as a card (Bird Models' press kit): who makes Bird (Bird Models, co-founded by Arthur "
        "Dubrou, headquartered in Paris), the model, where to use it, the press contact. For any "
        "question about you, Bird Models (or Bird AI) or Arthur Dubrou; never for another company or person.",
        {"about": {"type": "string", "enum": ["bird", "company", "founder", "contact"],
                   "description": "bird (you, the assistant), company (Bird Models), founder (Arthur Dubrou), contact "
                   "(press contact)."}},
        ["about"],
    )
)  # fmt: skip
# Bird's drawings (birds/harness/tools/draw.py): a scene of named, vetted shapes composed by Bird, rendered as SVG
OPENDATA_SCHEMAS.append(
    _fn(
        "draw_scene",
        "Make a simple drawing shown as a card: an illustration, a scene, a child's drawing, a greeting card or a logo "
        "sketch, composed by Bird from vetted shapes (animals, people, houses, trees, vehicles, sky, basic shapes) and "
        "rendered as SVG and PNG. Never a photo, a chart of figures, a formula or a flowchart. Never draw in text.",
        {
            "subject": {**_S, "description": "What to draw, in the user's words, e.g. un mouton dans un pré."},
            "style": {"type": "string", "enum": ["flat", "line", "crayon"], "description": "Optional style."},
            "edit": {"type": "string", "enum": ["new", "change"],
                     "description": "change: a change to the drawing shown (add a sun, in blue, bigger)."},
        },
        ["subject"],
    )
)  # fmt: skip
# the electricity mix now (birds/harness/tools/opendata/energy.py): RTE éCO2mix via ODRÉ, and the greener slot
OPENDATA_SCHEMAS.append(
    _fn(
        "energy_now",
        "The French national electricity mix right now (RTE éCO2mix, via ODRÉ): carbon intensity in g CO2/kWh "
        "compared with the past week, production by source, the past 24 hours, and the next greener two-hour slot "
        "(an estimate from the past week, not a forecast). For « is the electricity green now? », « when should I "
        "run my washing machine tonight? ». Never for Bird's own consumption (that is the footprint panel).",
        {"when": {"type": "string", "enum": ["next", "tonight", "today", "tomorrow"],
                  "description": "Where to look for the greener slot: next (the coming 24 h, default), tonight, "
                  "today (the rest of it), tomorrow."}},
        ["when"],
    )
)  # fmt: skip
# « Vos droits et démarches » (birds/harness/tools/opendata/demarches.py): the official Service-Public.gouv.fr fiche,
# from Bird's local index of the DILA's datasets (no network at question time)
OPENDATA_SCHEMAS.append(
    _fn(
        "find_demarche",
        "The official Service-Public.gouv.fr fiche (DILA) for an administrative procedure or a right in France, as a "
        "card: its situations, numbered steps, conditions, CERFA forms with their links, the competent body, the "
        "delays it writes and the date it was updated. For leaves, identity papers, civil status, benefits, work, "
        "housing, taxes, elections. Never state a rule, an amount or a delay the fiche does not give.",
        {
            "query": {**_S, "description": "The need in the user's words, e.g. congé paternité salarié."},
            "situation": {**_S, "description": "Optional: the user's situation in their words, e.g. né à l'étranger."},
        },
        ["query"],
    )
)  # fmt: skip
# recipes (birds/harness/tools/opendata/recipe.py): the schema.org/Recipe a web page publishes, as a card
OPENDATA_SCHEMAS.append(
    _fn(
        "find_recipe",
        "A cooking recipe from the web, shown as a card built from the page's own structured data (schema.org/"
        "Recipe): title, publisher and link, times, servings with a control that rescales the quantities, checkable "
        "ingredients, numbered steps. For « recette de la blanquette de veau », « comment faire des crêpes ? », "
        "\"a recipe for banana bread\". Never for the other senses of « recette » (tax receipts, takings, software "
        "acceptance, « la recette du succès »), nor to write or adapt the user's own recipe. Never invent a recipe: "
        "when no page publishes one, answer from the search results.",
        {
            "query": {**_S, "description": "The dish, in the user's words, e.g. blanquette de veau."},
            "servings": {"type": "integer", "minimum": 1, "maximum": 100,
                         "description": "Optional: the number of people asked, e.g. 8 (the card rescales)."},
        },
        ["query"],
    )
)  # fmt: skip
# Bird's diagrams (birds/harness/tools/diagram.py): Mermaid written by Bird's composer, read and drawn by the harness
OPENDATA_SCHEMAS.append(
    _fn(
        "make_diagram",
        "Make a diagram shown as a card: a flowchart or process, an org chart, a sequence diagram, a Gantt chart or a "
        "mind map. Bird writes it in Mermaid, checks it and draws it as SVG and PNG, versioned turn after turn. Never "
        "a chart of figures, a drawing or a Venn diagram. Never write Mermaid, ASCII or a diagram in the answer.",
        {
            "subject": {**_S, "description": "What the diagram shows, in the user's words, e.g. le processus de "
                        "recrutement."},
            "kind": {"type": "string", "enum": ["flowchart", "orgchart", "sequence", "gantt", "mindmap"],
                     "description": "Optional kind."},
            "edit": {"type": "string", "enum": ["new", "change"],
                     "description": "change: a change to the diagram shown (add a step, rename a box, horizontal)."},
        },
        ["subject"],
    )
)  # fmt: skip
# QR codes (birds/harness/tools/qr.py): computed by Bird (segno), values from the user's own words, nothing logged
OPENDATA_SCHEMAS.append(
    _fn(
        "make_qr",
        "Make a QR code shown as a card (SVG and PNG): a web link, a text, a Wi-Fi network (name, password), a "
        "contact card (vCard) or a SEPA payment (EPC: IBAN, beneficiary, amount). Every value must be one the user "
        "wrote; never invent one. Never to read or scan a QR code.",
        {
            "kind": {"type": "string", "enum": ["url", "text", "wifi", "vcard", "epc"]},
            "data": {**_S, "description": "url or text: the link or the text, as written."},
            "ssid": {**_S, "description": "wifi: the network name."},
            "password": {**_S, "description": "wifi: the password."},
            "name": {**_S, "description": "vcard: the person's name."},
            "phone": {**_S, "description": "vcard: phone."},
            "email": {**_S, "description": "vcard: email."},
            "org": {**_S, "description": "vcard: company."},
            "iban": {**_S, "description": "epc: the IBAN."},
            "beneficiary": {**_S, "description": "epc: the beneficiary's name."},
            "amount": {**_S, "description": "epc: amount in euros, e.g. 120.50."},
            "reference": {**_S, "description": "epc: payment reference."},
        },
        ["kind"],
    )
)  # fmt: skip
# the person's MCP connectors (birds/harness/tools/connectors.py, docs/MCP.md): a card, the person clicks to connect
OPENDATA_SCHEMAS.append(
    _fn(
        "connect_mcp",
        "Show a card to add one of the user's MCP connectors (a service such as Notion or Linear, or an https address "
        "they gave), to remove one, or to list theirs. Bird looks it up in its checked catalogue and the official MCP "
        "registry; the user clicks Connect on the card. Never say it is connected; never for a question about MCP.",
        {
            "action": {"type": "string", "enum": ["add", "remove", "list"]},
            "name": {**_S, "description": "The service or the https address, as the user wrote it."},
        },
        ["action"],
    )
)  # fmt: skip
OPENDATA_NAMES = [t["function"]["name"] for t in OPENDATA_SCHEMAS]
OPENDATA_EXAMPLES = {
    "work_calendar": '{"period": "2027-05", "zone": "metropole"}',
    "lookup_entity": '{"name": "Airbus"}',
    "get_statistics": '{"indicator": "chômage", "places": "France, Allemagne", "since": "2015"}',
    "find_tenders": '{"query": "nettoyage de locaux", "where": "59"}',
    "find_papers": '{"query": "batteries sodium-ion", "order": "recent"}',
    "find_commune": '{"name": "Roubaix"}',
    "get_quote": '{"symbols": "LVMH, Hermès", "range": "1y"}',
    "plot_function": '{"expr": "sin(x) ; cos(x)", "range": "-2π:2π"}',
    "route_travel": '{"from": "Paris", "to": "Lyon", "mode": "car"}',
    "check_identifier": '{"value": "FR76 3000 6000 0112 3456 7890 189", "kind": "iban"}',
    "water_quality": '{"commune": "Lille"}',
    "groundwater_level": '{"commune": "Lille"}',
    "station_traffic": '{"station": "Lyon Part-Dieu"}',
    "energy_now": '{"when": "tonight"}',
    "air_quality": '{"place": "Lyon"}',
    "natural_risks": '{"place": "20 avenue de Ségur 75007 Paris"}',
    "energy_label": '{"place": "Roubaix"}',
    "find_medicine": '{"name": "Doliprane 1000 mg comprimé"}',
    "fuel_prices": '{"place": "Lyon", "fuel": "gazole"}',
    "find_school": '{"place": "Roubaix", "kind": "college"}',
    "find_demarche": '{"query": "congé paternité salarié"}',
    "get_brief": '{"day": "today", "place": "Lyon"}',
    "about_bird": '{"about": "founder"}',
    "draw_scene": '{"subject": "un mouton dans un pré"}',
    "find_recipe": '{"query": "blanquette de veau", "servings": 6}',
    "make_diagram": '{"subject": "l\'équipe commerciale", "kind": "orgchart"}',
    "make_qr": '{"kind": "url", "data": "https://bird.fr"}',
    "connect_mcp": '{"action": "add", "name": "Notion"}',
}
# what the settings panel says about each tool (birds.web.server.tools_info)
OPENDATA_TEXT = {
    "work_calendar": (
        "Jours fériés, jours ouvrés et vacances scolaires (calendrier.api.gouv.fr, Nager.Date, Éducation nationale)",
        "Public holidays, working days and French school holidays (calendrier.api.gouv.fr, Nager.Date, Education)",
    ),
    "lookup_entity": ("Fiches Wikipédia et Wikidata", "Wikipedia and Wikidata cards"),
    "get_statistics": (
        "Statistiques officielles en graphique (Eurostat, Banque mondiale, Insee)",
        "Official statistics as charts (Eurostat, World Bank, INSEE)",
    ),
    "find_tenders": ("Appels d'offres publics (BOAMP)", "French public tenders (BOAMP)"),
    "find_papers": ("Publications scientifiques (OpenAlex, Crossref)", "Scholarly works (OpenAlex, Crossref)"),
    "find_commune": (
        "Communes et adresses (geo.api.gouv.fr, Base Adresse Nationale)",
        "Communes and addresses (geo.api.gouv.fr, national address base)",
    ),
}
OPENDATA_TEXT["station_traffic"] = (
    "Fréquentation annuelle d’une gare française (SNCF Gares & Connexions)",
    "Annual French station passenger traffic (SNCF Gares & Connexions)",
)
OPENDATA_TEXT["groundwater_level"] = (
    "Niveau des nappes phréatiques près d’une commune française (Hub’Eau, BRGM)",
    "Groundwater levels near a French commune (Hub’Eau, BRGM)",
)
OPENDATA_TEXT["water_quality"] = (
    "Qualité de l'eau du robinet par commune : contrôle sanitaire des ARS (Hub'Eau)",
    "Tap water quality by French commune: health agency checks (Hub'Eau)",
)
OPENDATA_TEXT["energy_now"] = (
    "Électricité en France maintenant : intensité carbone, mix par source et prochain créneau plus vert (RTE éCO2mix)",
    "French electricity right now: carbon intensity, mix by source and the next greener slot (RTE éCO2mix)",
)
OPENDATA_TEXT["air_quality"] = (
    "Qualité de l'air et pollens d'un lieu, maintenant et sur 4 jours : indice européen (Open-Meteo, CAMS)",
    "Air quality and pollens at a place, now and over 4 days: European index (Open-Meteo, CAMS)",
)
OPENDATA_TEXT["natural_risks"] = (
    "Risques naturels et technologiques d'une adresse ou d'une commune française (Géorisques)",
    "Natural and technological risks of a French address or commune (Géorisques)",
)
OPENDATA_TEXT["energy_label"] = (
    "Étiquettes énergie (DPE) d'une commune ou d'un code postal : répartition A à G, passoires, médianes (ADEME)",
    "Energy labels (DPE) of a French commune or postcode: spread from A to G, F and G share, medians (ADEME)",
)
OPENDATA_TEXT["find_medicine"] = (
    "Fiche officielle d'un médicament : composition, remboursement, avis HAS (base publique des médicaments)",
    "A medicine's official record: composition, reimbursement, HAS opinions (French public medicines database)",
)
OPENDATA_TEXT["fuel_prices"] = (
    "Prix des carburants près d'une commune : stations les moins chères, date de chaque prix (données du gouvernement)",
    "Fuel prices near a French commune: cheapest stations, the day of each price (French government open data)",
)
OPENDATA_TEXT["find_school"] = (
    "Écoles, collèges et lycées d'une commune : adresse, téléphone, public ou privé (Annuaire de l'éducation)",
    "Schools, collèges and lycées of a French commune: address, telephone, public or private (Ministry directory)",
)
OPENDATA_TEXT["find_demarche"] = (
    "Vos droits et démarches : la fiche officielle de Service-Public.gouv.fr (DILA), ses étapes, cerfa et délais",
    "Your rights and procedures in France: the official Service-Public.gouv.fr fiche (DILA), steps, forms, delays",
)
OPENDATA_TEXT["get_quote"] = (
    "Cours de bourse, cryptoactifs et devises en fiche et graphique (Twelve Data, CoinGecko, BCE)",
    "Share, crypto and currency prices as a card and a chart (Twelve Data, CoinGecko, ECB)",
)
OPENDATA_TEXT["plot_function"] = (
    "Graphique scientifique : fonctions, courbes paramétriques et polaires, racines et extrema (calcul de Bird)",
    "Scientific graph: functions, parametric and polar curves, roots and extrema (computed by Bird)",
)
OPENDATA_TEXT["find_recipe"] = (
    "Recettes de cuisine du web en fiche : ingrédients à cocher, étapes, quantités recalculées selon le nombre de "
    "personnes (données structurées de la page, source citée)",
    "Cooking recipes from the web as a card: checkable ingredients, steps, quantities rescaled to the number of "
    "people (the page's structured data, source cited)",
)
# a chart or a graph of their own (plot_function: the scientific grapher's card)
CHART_TOOLS = {"get_statistics", "get_quote", "plot_function"}  # draw into answer.charts: make_chart is withdrawn for that turn
OPENDATA_TEXT["route_travel"] = (
    "Itinéraires en voiture, à pied ou à vélo, durée et distance, tracés sur la carte (IGN Géoplateforme)",
    "Routes by car, on foot or by bike, time and distance, drawn on the map (IGN Géoplateforme)",
)
OPENDATA_TEXT["check_identifier"] = (
    "Vérification d'IBAN, de SIREN / SIRET et de numéro de TVA intracommunautaire (calcul de Bird, VIES)",
    "IBAN, SIREN / SIRET and EU VAT number checks (computed by Bird, VIES)",
)
OPENDATA_TEXT["get_brief"] = (
    "Brief du matin : météo du jour, soleil, jour ouvré et vacances, titres de presse avec leurs liens, EUR/USD",
    "Morning brief: the day's weather, sun, working day and holidays, headlines with their links, EUR/USD",
)
OPENDATA_TEXT["about_bird"] = (
    "Fiche officielle de Bird : Bird Models, son cofondateur, le modèle, le contact presse (dossier de presse)",
    "Bird's official card: Bird Models, its co-founder, the model, the press contact (press kit)",
)
OPENDATA_TEXT["draw_scene"] = (
    "Dessins simples : illustrations, scènes, dessins d'enfant, cartes de vœux, esquisses de logo (formes de Bird, SVG "
    "et PNG)",
    "Simple drawings: illustrations, scenes, children's drawings, greeting cards, logo sketches (Bird's shapes, SVG and "
    "PNG)",
)
OPENDATA_TEXT["make_diagram"] = (
    "Schémas : logigrammes, organigrammes, diagrammes de séquence, Gantt, cartes mentales (syntaxe Mermaid, SVG et PNG, "
    "versions successives)",
    "Diagrams: flowcharts, org charts, sequence diagrams, Gantt charts, mind maps (Mermaid syntax, SVG and PNG, "
    "successive versions)",
)
OPENDATA_TEXT["make_qr"] = (
    "QR codes : lien, texte, Wi-Fi, carte de contact, paiement SEPA (calcul local, rien n'est enregistré)",
    "QR codes: link, text, Wi-Fi, contact card, SEPA payment (computed locally, nothing is stored)",
)
OPENDATA_TEXT["connect_mcp"] = (
    "Connecteurs MCP : ajouter, retirer, lister les vôtres (catalogue vérifié de Bird, registre MCP officiel ; rien "
    "n'est connecté sans votre clic)",
    "MCP connectors: add, remove, list yours (Bird's checked catalogue, the official MCP registry; nothing connects "
    "without your click)",
)
