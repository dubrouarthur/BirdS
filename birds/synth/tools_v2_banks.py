"""Slot banks of the « tools » family (birds/synth/tools_v2.py): names, places, amounts, subjects, FR and EN.

Plain lists, nothing computed. Values are what a person types; the tool arguments copy them (never a guess). Fictional
companies are marked as such; real public names (towns, listed companies, landmarks) are ordinary user words.
"""

from __future__ import annotations

TOWNS_FR = """Lyon Marseille Lille Nantes Bordeaux Toulouse Strasbourg Nice Rennes Montpellier Brest Grenoble Dijon Annecy
Chamonix Rouen Reims Tours Angers Metz Nancy Caen Limoges Poitiers Orléans Amiens Besançon Perpignan Pau Bayonne Biarritz
La_Rochelle Quimper Lorient Vannes Saint-Malo Avignon Nîmes Arles Aix-en-Provence Toulon Cannes Antibes Ajaccio Bastia
Clermont-Ferrand Saint-Étienne Valence Chambéry Colmar Mulhouse Troyes Le_Havre Cherbourg Calais Dunkerque Roubaix
Tourcoing Le_Mans Laval Niort Angoulême Bourges Chartres Auxerre Mâcon Vichy Albi Rodez Cahors Tarbes Lourdes Carcassonne
Narbonne Béziers Sète Gap Briançon Évian-les-Bains Saint-Nazaire Vierzon Épinal Verdun Arras Lens Beauvais Compiègne
Versailles Boulogne-Billancourt Montreuil Nanterre Créteil Saint-Denis Argenteuil Vincennes Paris""".split()
TOWNS_FR = [t.replace("_", " ") for t in TOWNS_FR] + ["La Baule", "Le Puy-en-Velay", "Aix-les-Bains", "Fort-de-France",
                                                      "Saint-Denis de La Réunion", "Pointe-à-Pitre"]
# world towns: (French spelling, English spelling)
WORLD = [("Londres", "London"), ("Bruxelles", "Brussels"), ("Genève", "Geneva"), ("Lausanne", "Lausanne"),
         ("Berlin", "Berlin"), ("Munich", "Munich"), ("Rome", "Rome"), ("Milan", "Milan"), ("Madrid", "Madrid"),
         ("Barcelone", "Barcelona"), ("Lisbonne", "Lisbon"), ("Porto", "Porto"), ("Amsterdam", "Amsterdam"),
         ("Vienne", "Vienna"), ("Prague", "Prague"), ("Varsovie", "Warsaw"), ("Copenhague", "Copenhagen"),
         ("Stockholm", "Stockholm"), ("Oslo", "Oslo"), ("Dublin", "Dublin"), ("Édimbourg", "Edinburgh"),
         ("Athènes", "Athens"), ("Istanbul", "Istanbul"), ("Montréal", "Montreal"), ("Québec", "Quebec City"),
         ("New York", "New York"), ("Chicago", "Chicago"), ("San Francisco", "San Francisco"), ("Tokyo", "Tokyo"),
         ("Séoul", "Seoul"), ("Singapour", "Singapore"), ("Sydney", "Sydney"), ("Dakar", "Dakar"),
         ("Casablanca", "Casablanca"), ("Tunis", "Tunis"), ("Marrakech", "Marrakesh"), ("Abidjan", "Abidjan"),
         ("Bangkok", "Bangkok"), ("Mexico", "Mexico City"), ("Buenos Aires", "Buenos Aires")]  # fmt: skip
TOWNS_EN = [en for _fr, en in WORLD] + ["Paris", "Lyon", "Marseille", "Nice", "Bordeaux", "Toulouse", "Lille",
                                        "Nantes", "Strasbourg", "Manchester", "Bristol", "Boston", "Seattle",
                                        "Toronto", "Vancouver", "Melbourne", "Cape Town", "Zurich", "Hamburg"]
DAYS_FR = ["demain", "aujourd'hui", "ce soir", "après-demain", "lundi", "mardi", "mercredi", "jeudi", "vendredi",
           "samedi", "dimanche", "ce week-end", "samedi prochain", "jeudi prochain", "demain matin",
           "demain après-midi", "cet après-midi", "dimanche matin"]
DAYS_EN = ["tomorrow", "today", "tonight", "on Monday", "on Tuesday", "on Wednesday", "on Thursday", "on Friday",
           "on Saturday", "on Sunday", "this weekend", "next Saturday", "tomorrow morning", "this afternoon"]
# kinds of place: (singular, plural, indefinite article, OSM key the harness knows, English plural)
KINDS = [("pharmacie", "pharmacies", "une", "pharmacy", "pharmacies"),
         ("boulangerie", "boulangeries", "une", "bakery", "bakeries"),
         ("restaurant", "restaurants", "un", "restaurant", "restaurants"),
         ("café", "cafés", "un", "cafe", "cafes"),
         ("supermarché", "supermarchés", "un", "supermarket", "supermarkets"),
         ("hôtel", "hôtels", "un", "hotel", "hotels"),
         ("parking", "parkings", "un", "parking", "car parks"),
         ("borne de recharge", "bornes de recharge", "une", "charging station", "EV charging stations"),
         ("distributeur de billets", "distributeurs de billets", "un", "atm", "cash machines"),
         ("musée", "musées", "un", "museum", "museums"),
         ("médecin", "médecins", "un", "doctors", "doctors"),
         ("hôpital", "hôpitaux", "un", "hospital", "hospitals"),
         ("bureau de poste", "bureaux de poste", "un", "post office", "post offices"),
         ("librairie", "librairies", "une", "bookshop", "bookshops"),
         ("salle de sport", "salles de sport", "une", "gym", "gyms"),
         ("station-service", "stations-service", "une", "fuel", "petrol stations"),
         ("coworking", "coworkings", "un", "coworking", "coworking spaces"),
         ("pizzeria", "pizzerias", "une", "pizza", "pizza places"),
         ("dentiste", "dentistes", "un", "dentist", "dentists"),
         ("bar", "bars", "un", "bar", "bars"),
         ("cinéma", "cinémas", "un", "cinema", "cinemas"),
         ("parc", "parcs", "un", "park", "parks")]  # fmt: skip
# landmarks: (article, name) — « près de la gare de Lyon », « au Louvre »
LANDMARKS = [("la", "gare de Lyon"), ("la", "gare Montparnasse"), ("la", "gare du Nord"), ("le", "Louvre"),
             ("la", "tour Eiffel"), ("le", "Vieux-Port"), ("la", "place Bellecour"), ("la", "Part-Dieu"),
             ("le", "Capitole"), ("la", "place Stanislas"), ("l'", "aéroport de Nantes"), ("la", "Défense"),
             ("le", "Mont-Saint-Michel"), ("la", "cathédrale de Strasbourg"), ("la", "place de la Comédie"),
             ("la", "Grand-Place de Lille"), ("le", "Panthéon"), ("la", "basilique de Fourvière"),
             ("le", "château de Versailles"), ("la", "gare Saint-Charles"), ("le", "jardin du Luxembourg"),
             ("la", "place du Capitole"), ("l'", "hôtel de ville de Rennes"), ("la", "cité de Carcassonne"),
             ("le", "port de La Rochelle"), ("la", "Promenade des Anglais"), ("le", "Grand Palais"),
             ("l'", "Opéra Garnier"), ("le", "musée des Confluences"), ("la", "gare de Bordeaux Saint-Jean")]  # fmt: skip
LANDMARKS_EN = ["the Eiffel Tower", "the Louvre", "Gare du Nord", "the Old Port of Marseille", "Notre-Dame",
                "Montmartre", "the Arc de Triomphe", "La Défense", "Place Bellecour", "Bordeaux Saint-Jean station",
                "the Palace of Versailles", "Mont Saint-Michel", "Lyon Part-Dieu station", "the Promenade des Anglais"]
# addresses (fictional numbers on real street names)
STREETS = ["12 rue de la République, Lyon", "8 avenue Jean Médecin, Nice", "25 rue Sainte-Catherine, Bordeaux",
           "3 place du Général de Gaulle, Lille", "40 cours Mirabeau, Aix-en-Provence", "15 rue Nationale, Tours",
           "6 quai de la Fosse, Nantes", "18 boulevard Haussmann, Paris", "2 rue des Halles, Dijon",
           "9 avenue Foch, Metz", "31 rue d'Alsace-Lorraine, Toulouse", "7 place Kléber, Strasbourg"]
# companies: real well-known French companies (users ask about them) and SIRENs typed as such
COMPANIES = ["Decathlon", "Michelin", "Danone", "Saint-Gobain", "Leroy Merlin", "Bonduelle", "Lactalis",
             "Biocoop", "Doctolib", "BlaBlaCar", "Back Market", "Alan", "Qonto", "Mirakl", "Contentsquare",
             "Ledger", "Pernod Ricard", "Sodexo", "Bouygues", "Vinci", "Eiffage", "Orano", "Thales", "Safran",
             "Dassault Systèmes", "Capgemini", "Sopra Steria", "Atos", "Ubisoft", "Nexity", "Fnac Darty",
             "Picard Surgelés", "Le Slip Français", "Veja", "Ynsect", "Malt", "Swile", "PayFit", "Ornikar",
             "Lydia", "Vestiaire Collective", "ManoMano", "Sézane", "Blédina", "Andros", "Bic", "Somfy", "Seb",
             "Rossignol", "Petit Bateau", "Armor-Lux", "La Poste", "SNCF Voyageurs", "Groupe Rocher",
             "Système U", "Intermarché", "Boulanger", "Kiabi", "Norauto", "Feu Vert"]
SIRENS = ["552 032 534", "542 051 180", "389 058 447", "775 670 417", "784 671 695", "552 100 554", "403 106 537",
          "410 409 460", "808 332 670", "542 107 651", "327 733 184", "385 129 556", "330 703 844", "433 466 570"]
# currencies: (French word as typed, English word, ISO code)
CURRENCIES = [("dollars", "dollars", "USD"), ("euros", "euros", "EUR"), ("livres sterling", "pounds", "GBP"),
              ("yens", "yen", "JPY"), ("francs suisses", "Swiss francs", "CHF"),
              ("dollars canadiens", "Canadian dollars", "CAD"), ("dollars australiens", "Australian dollars", "AUD"),
              ("yuans", "yuan", "CNY"), ("couronnes suédoises", "Swedish kronor", "SEK"),
              ("couronnes danoises", "Danish kroner", "DKK"), ("couronnes norvégiennes", "Norwegian kroner", "NOK"),
              ("zlotys", "zloty", "PLN"), ("roupies indiennes", "Indian rupees", "INR"), ("reais", "reais", "BRL"),
              ("pesos mexicains", "Mexican pesos", "MXN"), ("wons", "won", "KRW"),
              ("dollars de Singapour", "Singapore dollars", "SGD"), ("rands", "rand", "ZAR"),
              ("livres turques", "Turkish lira", "TRY"), ("couronnes tchèques", "Czech koruna", "CZK"),
              ("forints", "forints", "HUF"), ("dollars de Hong Kong", "Hong Kong dollars", "HKD")]  # fmt: skip
# synthetic ECB-like reference rates (units per 1 EUR) for the procedural tool results; jittered at use, never facts
ECB_RATES = {"USD": 1.08, "GBP": 0.85, "JPY": 162.0, "CHF": 0.94, "CAD": 1.47, "AUD": 1.62, "CNY": 7.8, "SEK": 11.3,
             "DKK": 7.46, "NOK": 11.6, "PLN": 4.3, "INR": 90.0, "BRL": 6.1, "MXN": 19.5, "KRW": 1450.0,
             "SGD": 1.45, "ZAR": 20.0, "TRY": 35.0, "CZK": 25.2, "HUF": 395.0, "HKD": 8.4}
# amounts as typed (text, value)
AMOUNTS = [("100", 100), ("250", 250), ("50", 50), ("1 000", 1000), ("1000", 1000), ("2 500", 2500), ("75", 75),
           ("12", 12), ("19,99", 19.99), ("349", 349), ("1 200", 1200), ("15 000", 15000), ("80", 80), ("3 400", 3400),
           ("99", 99), ("500", 500), ("42", 42), ("620", 620), ("1 850", 1850), ("10 000", 10000), ("7,50", 7.5),
           ("230", 230), ("45", 45), ("4 999", 4999)]  # fmt: skip
AMOUNTS_EN = [("100", 100), ("250", 250), ("50", 50), ("1,000", 1000), ("2,500", 2500), ("75", 75), ("19.99", 19.99),
              ("349", 349), ("1,200", 1200), ("15,000", 15000), ("80", 80), ("500", 500), ("42", 42), ("620", 620),
              ("10,000", 10000), ("7.50", 7.5), ("230", 230)]  # fmt: skip
# listed instruments as typed
QUOTES = ["LVMH", "Hermès", "TotalEnergies", "Airbus", "L'Oréal", "Schneider Electric", "Sanofi", "BNP Paribas",
          "Kering", "Danone", "Michelin", "Capgemini", "Dassault Systèmes", "Stellantis", "Renault", "Orange",
          "Air Liquide", "Safran", "Thales", "Vinci", "CAC 40", "bitcoin", "ethereum", "EUR/USD", "Apple",
          "Microsoft", "Nvidia", "Tesla", "Amazon", "Alphabet", "ASML", "SAP", "Siemens", "Nasdaq", "S&P 500",
          "DAX", "Euro Stoxx 50", "solana", "EUR/GBP", "Ubisoft", "Accor", "Carrefour", "Bouygues", "Publicis"]
QUOTE_RANGES = [("sur un mois", "over a month", "1m"), ("sur 6 mois", "over six months", "6m"),
                ("sur un an", "over a year", "1y"), ("sur 5 ans", "over five years", "5y")]
# statistics: (French word, English word, the catalogue's indicator key: what the native call carries)
INDICATORS = [("chômage", "unemployment", "unemployment"), ("inflation", "inflation", "inflation"),
              ("PIB", "GDP", "gdp"), ("population", "population", "population"),
              ("natalité", "birth rate", "birth_rate"), ("fécondité", "fertility rate", "fertility"),
              ("croissance du PIB", "GDP growth", "gdp_growth"), ("exportations", "exports", "exports"),
              ("créations d'entreprises", "business start-ups", "creations"),
              ("prix de l'électricité pour les entreprises", "electricity prices for businesses", "electricity")]
COUNTRIES_FR = ["France", "Allemagne", "Espagne", "Italie", "Belgique", "Portugal", "Pays-Bas", "Pologne", "Suède",
                "Irlande", "Grèce", "Autriche", "Danemark", "Finlande", "Royaume-Uni", "États-Unis", "Japon",
                "Canada", "Suisse", "Norvège"]
COUNTRIES_EN = ["France", "Germany", "Spain", "Italy", "Belgium", "Portugal", "the Netherlands", "Poland", "Sweden",
                "Ireland", "Greece", "Austria", "Denmark", "Finland", "the United Kingdom", "the United States",
                "Japan", "Canada", "Switzerland", "Norway"]
SINCE = [("2015", "2015"), ("2010", "2010"), ("2000", "2000"), ("2018", "2018"), ("2020", "2020"), ("2005", "2005")]
# public tenders: keywords, places
TENDER_KW = ["nettoyage de locaux", "restauration scolaire", "maintenance informatique", "travaux de voirie",
             "fourniture de mobilier", "transport scolaire", "éclairage public", "assurance des véhicules",
             "formation des agents", "audit énergétique", "espaces verts", "vidéoprotection", "téléphonie mobile",
             "rénovation thermique", "conseil juridique", "impression de documents", "gardiennage",
             "développement d'un site web", "fourniture de papier", "location de véhicules", "traduction",
             "désamiantage", "maîtrise d'œuvre", "panneaux photovoltaïques", "hébergement cloud"]
TENDER_WHERE = ["59", "Nord", "Bretagne", "Gironde", "69", "Rhône", "Occitanie", "Île-de-France", "13",
                "Bouches-du-Rhône", "Normandie", "Hauts-de-France", "44", "Loire-Atlantique", "Grand Est", "31",
                "Haute-Garonne", "Auvergne-Rhône-Alpes", "35", "Ille-et-Vilaine", "Pays de la Loire", "67"]
TENDER_DAYS = [("cette semaine", 7), ("ces 15 derniers jours", 15), ("depuis 10 jours", 10), ("ce mois-ci", 30)]
# scholarly works
PAPER_TOPICS = ["batteries sodium-ion", "apprentissage fédéré", "microplastiques dans l'eau douce",
                "photosynthèse artificielle", "CRISPR chez le blé", "petits modèles de langage",
                "sommeil et mémoire", "pollinisateurs sauvages", "hydrogène vert", "biodiversité des sols",
                "télétravail et productivité", "maladie de Lyme", "agrivoltaïsme", "recyclage du lithium",
                "îlots de chaleur urbains", "dyslexie chez l'enfant", "fusion nucléaire", "jumeaux numériques"]
PAPER_TOPICS_EN = ["sodium-ion batteries", "federated learning", "freshwater microplastics", "small language models",
                   "sleep and memory consolidation", "wild pollinators", "green hydrogen", "soil biodiversity",
                   "remote work productivity", "agrivoltaics", "lithium recycling", "urban heat islands",
                   "graph neural networks", "quantum error correction"]
DOIS = ["10.1038/s41586-020-2649-2", "10.1126/science.aaf2654", "10.1016/j.joule.2021.12.012",
        "10.1145/3442188.3445922", "10.1371/journal.pone.0185809", "10.48550/arXiv.2106.09685"]
# entities for an encyclopaedia card
ENTITIES = ["Airbus", "le Portugal", "l'UNESCO", "Marie Curie", "Victor Hugo", "le Mont Blanc", "la Loire",
            "l'ESA", "Jules Verne", "le Rhin", "Simone Veil", "l'OCDE", "la Camargue", "Ada Lovelace",
            "le Bauhaus", "la Corse", "l'Islande", "Louis Pasteur", "le CNRS", "la Banque mondiale",
            "Coco Chanel", "le Danube", "Gustave Eiffel", "le Groenland", "l'Antarctique", "Molière"]
ENTITIES_EN = ["Airbus", "Portugal", "UNESCO", "Marie Curie", "Victor Hugo", "Mont Blanc", "the Loire",
               "the European Space Agency", "Ada Lovelace", "the Bauhaus", "Iceland", "Louis Pasteur", "the OECD",
               "Gustave Eiffel", "Greenland", "the Rhine"]
# plot expressions (formula as typed)
PLOTS = [("sin(x)", "sinus"), ("x^2 - 3x + 2", ""), ("exp(-x^2)", ""), ("ln(x)", "logarithme"), ("1/x", ""),
         ("x^3 - x", ""), ("sqrt(x)", "racine carrée"), ("cos(2x)", ""), ("tan(x)", "tangente"),
         ("2x + 1", "droite"), ("abs(x)", "valeur absolue"), ("x*sin(x)", ""), ("exp(x)", "exponentielle"),
         ("sin(x) ; cos(x)", ""), ("x^2 ; 2x + 3", ""), ("1/(1+exp(-x))", "sigmoïde"), ("x^4 - 2x^2", ""),
         ("r = 1 + cos θ", "cardioïde"), ("r = 2 sin(3θ)", "rosace")]
PLOT_RANGES = ["-2π:2π", "-5:5", "0:10", "-10:10", "0:2π", "-3:3", "1:100"]
# identifiers as typed (well-formed and broken ones: the tool checks them, the call copies them)
IBANS = ["FR76 3000 6000 0112 3456 7890 189", "FR14 2004 1010 0505 0001 3M02 606", "DE89 3704 0044 0532 0130 00",
         "BE68 5390 0754 7034", "FR76 1027 8060 3100 0205 1490 144", "ES91 2100 0418 4502 0005 1332",
         "IT60 X054 2811 1010 0000 0123 456", "FR7630004000031234567890143", "GB29 NWBK 6016 1331 9268 19",
         "CH93 0076 2011 6238 5295 7", "FR76 3000 6000 0112 3456 7890 188"]
SIRETS = ["383 474 814 00027", "552 032 534 00013", "418 304 155 00028", "73282932000074", "542 107 651 00019"]
VATS = ["FR89383474814", "FR40303265045", "DE811569869", "BE0403170701", "FR 32 552 081 317", "IT00743110157"]
# communes for the water check and the commune card
COMMUNES = ["Lille", "Quimper", "Roubaix", "Vannes", "Colmar", "Albi", "Annecy", "Saint-Malo", "Rodez", "Bayonne",
            "Montauban", "Valence", "Niort", "Laval", "Épinal", "Tarbes", "Vichy", "Dax", "Agen", "Cognac",
            "Fougères", "Morlaix", "Dole", "Auch", "Millau", "Saumur", "Chinon", "Cholet", "Senlis", "Provins",
            "Honfleur", "Sarlat-la-Canéda", "Mende", "Foix", "Gap", "Digne-les-Bains", "Menton", "Uzès"]
# drawings: subjects as typed
DRAW_FR = ["un mouton dans un pré", "un chat qui dort", "une maison avec un jardin", "un bateau sur la mer",
           "un renard dans la forêt", "une fusée dans l'espace", "un sapin de Noël", "un phare sous la pluie",
           "un vélo devant une boulangerie", "deux oiseaux sur une branche", "un bonhomme de neige",
           "une carte d'anniversaire avec un gâteau", "un dragon gentil", "une vache à la montagne",
           "un tracteur dans un champ", "un panda qui mange du bambou", "une plage avec un parasol",
           "un hibou la nuit", "un château fort", "un logo avec une feuille verte", "une tortue et un lapin",
           "un ours polaire sur la banquise", "un arc-en-ciel au-dessus d'un village", "un train à vapeur"]
DRAW_EN = ["a sheep in a meadow", "a sleeping cat", "a house with a garden", "a boat at sea", "a fox in the woods",
           "a rocket in space", "a Christmas tree", "a lighthouse in the rain", "a snowman", "a birthday card with a cake",
           "a friendly dragon", "a panda eating bamboo", "an owl at night", "a castle", "a polar bear on the ice"]
DRAW_STYLES = [("au crayon", "in pencil", "crayon"), ("en traits", "as a line drawing", "line"),
               ("en aplats", "flat style", "flat")]
# the person's own history (recall / deliverables / memory)
RECALL_Q = ["budget 2027", "le compte rendu du CSE", "le salon de Lyon", "la migration vers le cloud",
            "le recrutement du stagiaire", "les tarifs de la boulangerie", "le planning des congés",
            "la refonte du site", "le séminaire d'équipe", "la note sur le télétravail", "les fournisseurs d'emballages",
            "le contrat de maintenance", "la présentation aux investisseurs", "le rapport RSE",
            "les chiffres du troisième trimestre", "le voyage à Lisbonne", "la formation Excel", "le devis Durand"]
RECALL_Q_EN = ["the 2027 budget", "the board meeting minutes", "the Lyon trade fair", "the cloud migration",
               "the intern hiring", "the holiday schedule", "the website redesign", "the team offsite",
               "the investor deck", "the Q3 figures", "the Lisbon trip", "the Durand quote"]
DELIVERABLES = ["présentation Q3", "ma présentation sur le télétravail", "le document sur la sécurité informatique",
                "mon tableau de suivi des dépenses", "le mail de relance au fournisseur", "la note RSE",
                "la présentation du séminaire", "mon plan de formation", "le compte rendu de la réunion de lundi",
                "le tableau des congés", "la fiche produit du sac à dos", "mon rapport mensuel"]
DELIVERABLES_EN = ["the Q3 deck", "my remote work presentation", "the IT security document", "my expense tracker",
                   "the follow-up email to the supplier", "the offsite presentation", "my monthly report"]
FORGET = ["je travaille chez SFR", "j'habite à Lyon", "je suis comptable", "mon chef s'appelle Marc",
          "je préfère les réponses courtes", "j'ai deux enfants", "je suis végétarien", "je fais du vélo le dimanche",
          "je prépare un marathon", "mon entreprise s'appelle Atelier Nova"]
FORGET_EN = ["I work at SFR", "I live in Lyon", "I am an accountant", "my manager is called Marc",
             "I prefer short answers", "I am vegetarian"]
MEMORY_TOPICS = ["mon travail", "mes préférences", "ma ville", "mes projets", "ma façon d'écrire", "mon équipe"]
# web search subjects (fresh information) — query in the user's language
NEWS_FR = ["les résultats des élections municipales", "la grève SNCF", "le prix du gazole", "le taux du livret A",
           "les annonces de la BCE", "le Salon de l'agriculture", "la réforme des retraites",
           "le prix de l'électricité en 2027", "la dernière mise à jour d'iOS", "le classement de la Ligue 1",
           "le match du PSG", "la météo des neiges dans les Alpes", "le Tour de France 2027",
           "les soldes d'hiver", "le SMIC au 1er janvier", "le plafond de la Sécurité sociale",
           "les nouvelles règles du télétravail", "le prix de l'or", "la hausse des loyers à Paris",
           "les vols annulés à Roissy"]
NEWS_EN = ["the latest ECB decision", "the SNCF strike", "the price of gold", "the Champions League results",
           "the new iPhone release date", "the minimum wage in France", "the latest inflation figures in the euro area",
           "the Paris rent cap", "the Tour de France route", "Roissy flight cancellations"]
FACTS_FR = ["la loi de Moore", "le théorème de Pythagore", "la photosynthèse", "la TVA intracommunautaire",
            "le RGPD", "la méthode Agile", "le statut d'auto-entrepreneur", "la blockchain"]
SEARCH_TECH = [("comment configurer un VPN sur un routeur", "router VPN setup"),
               ("corriger l'erreur 404 sur WordPress", "WordPress 404 error fix"),
               ("mettre à jour les pilotes d'une carte graphique", "update graphics drivers"),
               ("installer Python sur Windows", "install Python Windows")]
URLS = ["https://www.service-public.fr/particuliers/vosdroits/F1906", "https://fr.wikipedia.org/wiki/Gravelines",
        "https://www.insee.fr/fr/statistiques/2011101", "https://www.legifrance.gouv.fr/codes/texte_lc/LEGITEXT000006072050",
        "https://www.economie.gouv.fr/entreprises/tva", "https://www.ademe.fr/expertises/batiment",
        "https://www.lemonde.fr/economie/article/2026/11/30/le-marche-de-l-emploi.html",
        "https://blog.example.org/2026/10/teletravail-bilan", "https://www.ecologie.gouv.fr/politiques-publiques/energies-renouvelables",
        "https://docs.python.org/3/library/datetime.html", "https://www.data.gouv.fr/fr/datasets/base-sirene/",
        "https://en.wikipedia.org/wiki/Small_language_model", "https://www.bbc.com/news/business-67890123",
        "https://www.francetravail.fr/candidat/mes-droits-aux-aides.html"]
FILES = ["rapport_annuel_2026.pdf", "contrat_prestataire.docx", "ventes_T3.xlsx", "budget_2027.xlsx",
         "compte_rendu_CSE.pdf", "devis_Durand.pdf", "notes_reunion.md", "export_clients.csv", "cahier_des_charges.docx",
         "facture_novembre.pdf", "planning_equipe.xlsx", "procedure_achats.pdf", "CV_candidat.pdf", "inventaire.csv",
         "bilan_carbone_2025.pdf", "charte_teletravail.docx", "statuts_association.pdf", "roadmap_produit.md"]
FILES_EN = ["annual_report_2026.pdf", "supplier_contract.docx", "q3_sales.xlsx", "budget_2027.xlsx",
            "meeting_notes.md", "customers_export.csv", "requirements.docx", "invoice_november.pdf",
            "team_schedule.xlsx", "carbon_report_2025.pdf"]
# brief, about
ABOUT_FR = {"bird": ["qui es-tu exactement", "présente-toi en deux mots", "tu es quel assistant au juste",
                     "dis-m'en plus sur toi, Bird", "c'est quoi Bird", "tu peux te présenter"],
            "company": ["c'est quoi Bird Models", "parle-moi de l'entreprise Bird Models",
                        "Bird Models, c'est quelle entreprise", "qui est derrière Bird"],
            "founder": ["qui a fondé Bird Models", "qui est le fondateur de Bird", "le fondateur de Bird Models c'est qui"],
            "contact": ["comment contacter le service presse de Bird", "contact presse de Bird Models",
                        "je suis journaliste, qui contacter chez Bird Models"]}
ABOUT_EN = {"bird": ["tell me about yourself, Bird", "what exactly is Bird", "introduce yourself briefly"],
            "company": ["what is Bird Models", "tell me about the company behind Bird"],
            "founder": ["who founded Bird Models", "who is Bird's founder"],
            "contact": ["press contact for Bird Models", "I'm a journalist, who do I contact at Bird Models"]}
# names for emails / people
PEOPLE = [("Paul", "paul.martin@exemple.fr"), ("Claire", "claire.dubois@exemple.fr"), ("Karim", "karim.benali@exemple.fr"),
          ("Sophie", "sophie.leroy@exemple.fr"), ("Julien", "julien.moreau@exemple.fr"), ("Inès", "ines.garcia@exemple.fr"),
          ("Thomas", "thomas.petit@exemple.fr"), ("Léa", "lea.fontaine@exemple.fr")]  # fmt: skip
# personal preferences blocks (the server's « Préférences de la personne »), FR and EN
ABOUT_ME = {"fr": ["Je suis comptable dans un cabinet à Nantes.", "Je dirige une petite agence de communication.",
                   "Je suis professeure de physique au lycée.", "Je travaille aux achats d'une PME industrielle.",
                   "Je suis développeur indépendant.", "Je gère les RH d'une association de 40 salariés."],
            "en": ["I am an accountant in a small firm.", "I run a small design studio.",
                   "I teach physics in a secondary school.", "I work in procurement for a manufacturer."]}
STYLE_ME = {"fr": ["Réponses courtes, sans fioritures.", "Tutoie-moi.", "Va droit au but.", "Des listes à puces si possible."],
            "en": ["Short answers please.", "Get to the point.", "Bullet points when it helps."]}
# « Vos droits et démarches » (find_demarche): a need of everyday administrative life as typed, and the query that
# keeps its words (shortened, never changed); worded apart from scripts/bench_demarches.py (the contamination gate)
DEMARCHE_FR = [("refaire mon passeport qui expire", "refaire mon passeport"),
               ("remplacer ma carte vitale abîmée", "remplacer ma carte vitale"),
               ("mettre à jour l'adresse sur ma carte grise", "adresse carte grise"),
               ("renouveler ma carte de séjour", "renouveler carte de séjour"),
               ("devenir français par naturalisation", "naturalisation"),
               ("récupérer un extrait d'acte de mariage", "extrait d'acte de mariage"),
               ("déclarer le décès de mon père", "déclarer le décès"),
               ("refaire un livret de famille égaré", "livret de famille"),
               ("toucher les APL pour mon studio", "APL"),
               ("demander la prime d'activité", "prime d'activité"),
               ("faire une demande d'AAH", "AAH"),
               ("partir en congé parental d'éducation", "congé parental d'éducation"),
               ("m'occuper de ma mère avec un congé de proche aidant", "congé de proche aidant"),
               ("prendre un congé sabbatique d'un an", "congé sabbatique"),
               ("faire reconnaître une maladie professionnelle", "maladie professionnelle"),
               ("transmettre un arrêt de travail à mon employeur", "arrêt de travail"),
               ("contester mon licenciement", "contester mon licenciement"),
               ("m'inscrire comme demandeur d'emploi", "demandeur d'emploi"),
               ("connaître mes droits au chômage après un CDD", "droits au chômage"),
               ("faire ma déclaration d'impôts en ligne", "déclaration d'impôts en ligne"),
               ("obtenir un logement HLM", "logement HLM"),
               ("signaler mon déménagement aux administrations", "signaler mon déménagement"),
               ("divorcer à l'amiable", "divorcer à l'amiable"),
               ("conclure un PACS", "conclure un PACS"),
               ("donner procuration à ma sœur pour voter", "procuration pour voter"),
               ("lancer ma micro-entreprise", "micro-entreprise"),
               ("déposer un permis de construire pour une extension", "permis de construire"),
               ("refaire mon permis de conduire volé", "permis de conduire volé"),
               ("demander ma retraite de base", "retraite de base"),
               ("avoir la complémentaire santé solidaire", "complémentaire santé solidaire"),
               ("faire une carte d'identité pour mon fils", "carte d'identité pour mon fils"),
               ("faire la demande de carte du combattant de mon grand-père", "carte du combattant")]  # fmt: skip
DEMARCHE_EN = [("get a French passport for my baby", "French passport"),
               ("apply for French citizenship", "French citizenship"),
               ("file my first income tax return in France", "income tax return"),
               ("claim unemployment benefits in France after my contract ends", "unemployment benefits"),
               ("take parental leave in France", "parental leave"),
               ("get a copy of my French birth certificate", "birth certificate"),
               ("apply for social housing in Paris", "social housing"),
               ("exchange my foreign licence for a French driving licence", "French driving licence"),
               ("register my used car in France", "register used car"),
               ("renew my residence permit in France", "residence permit")]  # fmt: skip
# the person's situation as typed, and the words kept as the call's situation
DEMARCHE_SIT_FR = [("je suis fonctionnaire", "fonctionnaire"), ("je suis en CDD", "CDD"),
                   ("je suis indépendant", "indépendant"), ("je suis étudiant", "étudiant"),
                   ("je vis à l'étranger", "vis à l'étranger"), ("je suis retraité", "retraité")]  # fmt: skip
DEMARCHE_SIT_EN = [("I'm a civil servant", "civil servant"), ("I'm self-employed", "self-employed"),
                   ("I live abroad", "live abroad"), ("I'm a student", "student")]  # fmt: skip
# recipes (find_recipe): a dish to cook as typed (plain name, then with its article); the query is the dish's own
# name. Dishes and wordings apart from scripts/bench_recipes.py (the contamination gate)
RECIPE_FR = [("gratin dauphinois", "un gratin dauphinois"), ("soupe à l'oignon", "une soupe à l'oignon"),
             ("tarte aux pommes", "une tarte aux pommes"), ("clafoutis aux cerises", "un clafoutis aux cerises"),
             ("hachis parmentier", "un hachis parmentier"), ("poulet basquaise", "un poulet basquaise"),
             ("velouté de potimarron", "un velouté de potimarron"), ("madeleines", "des madeleines"),
             ("pain perdu", "du pain perdu"), ("taboulé", "un taboulé"), ("far breton", "un far breton"),
             ("salade niçoise", "une salade niçoise"), ("galette des rois", "une galette des rois"),
             ("flan pâtissier", "un flan pâtissier"), ("cake au citron", "un cake au citron"),
             ("gnocchis maison", "des gnocchis maison"), ("brioche tressée", "une brioche tressée"),
             ("dahl de lentilles corail", "un dahl de lentilles corail"), ("chili sin carne", "un chili sin carne"),
             ("soupe au pistou", "une soupe au pistou"), ("tartiflette", "une tartiflette"),
             ("poireaux vinaigrette", "des poireaux vinaigrette"), ("riz au lait", "du riz au lait"),
             ("fondue savoyarde", "une fondue savoyarde")]  # fmt: skip
RECIPE_EN = ["shepherd's pie", "apple crumble", "french toast", "scones", "brownies", "guacamole", "tomato soup",
             "mac and cheese", "carrot cake", "fried rice", "beef stew", "pad thai", "focaccia", "granola",
             "minestrone", "lemon drizzle cake", "fish tacos", "vegetable stir fry"]  # fmt: skip
RECIPE_SERVINGS = [2, 3, 5, 6, 8, 10, 12]
