"""Road-route family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``ROUTE_YES``: (ask, arguments the route_travel call must carry): travel times and road distances between two
  places in France, with or without the mode (car, on foot, by bike), FR and EN, typed fast (no accent, a dash
  « Paris-Lyon »), and the asks the route card itself offers (« Trajet de A à B à pied », « Itinéraire de B à A … »);
  the route asks of the maps benches (``bench_maps.MAPS_REAL`` …) are among them, now answered with a real route;
- ``ROUTE_NO``: the look-alikes: a route as a plan (« feuille de route », « route to market »), a customer journey, a
  delivery round to optimise, public transport and flights (not a road route), one end only (the map's « comment
  aller à … »), an end abroad (the IGN graph covers France), the sky (« distance entre la Terre et la Lune »), a
  piece of writing that mentions a trip;
- ``ROUTE_ROUTER_YES``: clear asks the parser does not read (router-only, like ``opendata_router``).

Arguments are compared folded (accents, case); ``mode`` only where the ask says one.
"""

from __future__ import annotations

ROUTE_YES = [
    # the daily office question
    ("combien de temps Paris-Lyon en voiture", {"from": "Paris", "to": "Lyon", "mode": "car"}),
    ("combien de temps Paris-Lyon en voiture ?", {"from": "Paris", "to": "Lyon", "mode": "car"}),
    ("combien de temps pour aller de Lille à Paris", {"from": "Lille", "to": "Paris"}),
    ("combien de temps de Nantes à Rennes en voiture ?", {"from": "Nantes", "to": "Rennes", "mode": "car"}),
    ("en combien de temps on fait Bordeaux Toulouse à vélo ?", {"from": "Bordeaux", "to": "Toulouse", "mode": "bike"}),
    ("Paris Lyon en voiture combien de temps ?", {"from": "Paris", "to": "Lyon", "mode": "car"}),
    ("quel est le temps de trajet entre Lyon et Paris ?", {"from": "Lyon", "to": "Paris"}),
    ("temps de trajet en voiture entre Rennes et Nantes", {"from": "Rennes", "to": "Nantes", "mode": "car"}),
    ("temps de trajet à vélo de Nantes à Saint-Nazaire", {"from": "Nantes", "to": "Saint-Nazaire", "mode": "bike"}),
    ("durée du trajet Paris Bordeaux", {"from": "Paris", "to": "Bordeaux"}),
    ("combien de temps à pied entre la tour Eiffel et le Louvre ?", {"from": "tour Eiffel", "to": "Louvre",
                                                                     "mode": "pedestrian"}),
    ("trajet à pied de la gare de Lyon au Louvre", {"from": "gare de Lyon", "to": "Louvre", "mode": "pedestrian"}),
    ("itinéraire piéton de la gare du Nord au Louvre", {"from": "gare du Nord", "to": "Louvre", "mode": "pedestrian"}),
    ("itinéraire vélo de Tours à Amboise", {"from": "Tours", "to": "Amboise", "mode": "bike"}),
    ("trajet voiture Lyon Grenoble", {"from": "Lyon", "to": "Grenoble", "mode": "car"}),
    ("itinéraire de Lille à Arras", {"from": "Lille", "to": "Arras"}),
    ("itinéraire Lyon Grenoble", {"from": "Lyon", "to": "Grenoble"}),
    ("trajet paris marseille", {"from": "paris", "to": "marseille"}),
    ("itineraire lyon -> grenoble", {"from": "lyon", "to": "grenoble"}),
    ("comment aller à la tour Eiffel depuis la gare de Lyon", {"from": "gare de Lyon", "to": "tour Eiffel"}),
    ("comment aller a la gare de lyon depuis montparnasse", {"from": "montparnasse", "to": "gare de lyon"}),
    ("il me faudrait l'itinéraire de la gare de Lyon jusqu'à la tour Eiffel", {"from": "gare de Lyon",
                                                                              "to": "tour Eiffel"}),
    ("comment venir au parc des expositions de Bordeaux depuis la gare Saint-Jean",
     {"from": "gare Saint-Jean", "to": "parc des expositions de Bordeaux"}),
    # road distances (the card gives the straight line too)
    ("distance Paris Marseille", {"from": "Paris", "to": "Marseille"}),
    ("dis-moi la distance entre Lyon et Grenoble", {"from": "Lyon", "to": "Grenoble"}),
    ("combien de km entre Lyon et Marseille ?", {"from": "Lyon", "to": "Marseille"}),
    ("combien de kilomètres entre Nantes et Rennes", {"from": "Nantes", "to": "Rennes"}),
    ("combien de km de Paris à Lille", {"from": "Paris", "to": "Lille"}),
    ("distance entre Bordeaux et Toulouse", {"from": "Bordeaux", "to": "Toulouse"}),
    ("y a combien de km entre strasbourg et colmar", {"from": "strasbourg", "to": "colmar"}),
    ("Lyon Marseille c'est combien de km ?", {"from": "Lyon", "to": "Marseille"}),
    ("c'est loin Versailles de Paris", {"from": "Versailles", "to": "Paris"}),
    ("à quelle distance est Versailles de Paris ?", {"from": "Versailles", "to": "Paris"}),
    ("combien de km entre Brest et Rennes ?", {"from": "Brest", "to": "Rennes"}),
    ("distance entre la gare de Lyon et Bercy", {"from": "gare de Lyon", "to": "Bercy"}),
    # English
    ("how long to drive from Paris to Lyon", {"from": "Paris", "to": "Lyon", "mode": "car"}),
    ("how long is the drive from Lyon to Grenoble?", {"from": "Lyon", "to": "Grenoble", "mode": "car"}),
    ("how long does it take to walk from the Louvre to the Eiffel Tower?", {"from": "Louvre", "to": "Eiffel Tower",
                                                                            "mode": "pedestrian"}),
    ("how far is Lyon from Paris", {"from": "Lyon", "to": "Paris"}),
    ("distance between Marseille and Nice", {"from": "Marseille", "to": "Nice"}),
    ("how far is Bordeaux from Toulouse?", {"from": "Bordeaux", "to": "Toulouse"}),
    ("directions from Gare de Lyon to the Louvre", {"from": "Gare de Lyon", "to": "Louvre"}),
    # the asks the route card offers (« Pour continuer », route.js): another mode, the way back
    ("Trajet Paris → Lyon à vélo", {"from": "Paris", "to": "Lyon", "mode": "bike"}),
    ("Trajet Paris → Lyon à pied", {"from": "Paris", "to": "Lyon", "mode": "pedestrian"}),
    ("Trajet Lyon → Paris en voiture", {"from": "Lyon", "to": "Paris", "mode": "car"}),
    ("Trajet gare de Lyon → Louvre à vélo", {"from": "gare de Lyon", "to": "Louvre", "mode": "bike"}),
    ("Trajet Louvre → gare de Lyon à pied", {"from": "Louvre", "to": "gare de Lyon", "mode": "pedestrian"}),
    ("Trajet Nantes → Saint-Nazaire en voiture", {"from": "Nantes", "to": "Saint-Nazaire", "mode": "car"}),
    ("Route Paris → Lyon by bike", {"from": "Paris", "to": "Lyon", "mode": "bike"}),
    ("Route Lyon → Paris by car", {"from": "Lyon", "to": "Paris", "mode": "car"}),
    ("Route Louvre → Eiffel Tower on foot", {"from": "Louvre", "to": "Eiffel Tower", "mode": "pedestrian"}),
]  # fmt: skip

ROUTE_NO = [
    # a route as a plan or a metaphor
    "rédige la feuille de route du projet pour 2027",
    "quelle route to market pour notre SaaS ?",
    "fais une roadmap produit sur 6 mois",
    "décris le parcours client de notre boutique en ligne",
    "quel est le meilleur trajet de formation pour un manager",
    "comment optimiser les tournées de nos livreurs ?",
    "explique la trajectoire carbone de l'entreprise",
    "map the customer journey of a SaaS onboarding",
    # public transport, flights: not a road route
    "combien de temps en train de Paris à Lyon ?",
    "trajet Paris Lyon en TGV",
    "horaires du RER B de Châtelet à l'aéroport",
    "combien de temps de vol entre Paris et Nice ?",
    "how long is the flight from Paris to Nice?",
    "quel bus prendre de la gare à l'hôpital ?",
    # one end only: the map's « comment aller à … » (it asks or links)
    "comment aller à la tour Eiffel",
    "itinéraire pour aller à la gare Montparnasse",
    "comment se rendre au Stade de France",
    "how do I get to Orly airport",
    # an end abroad: the IGN graph covers France (the map keeps its straight line)
    "trajet lille bruxelles",
    "trajet client → fournisseur",
    "directions from London to Oxford",
    "c'est loin Annecy de Genève ?",
    "how many km from Lille to Brussels",
    # the sky, the user's own trip in writing, a calculation to explain
    "distance entre la Terre et la Lune",
    "rédige un mail pour dire que le trajet Paris Lyon dure 4 h",
    "écris un post LinkedIn sur mon trajet à vélo de Nantes à Saint-Nazaire",
    "comment calculer un temps de trajet à partir d'une vitesse moyenne ?",
    "combien de temps pour faire un rapport de 20 pages ?",
    "combien de temps de trajet par jour est raisonnable ?",
    "heure de pointe à Lyon, quel itinéraire ?",
    "how long does it take to learn Python?",
]

# route asks that sit in another family's "no" list (a weather look-alike): not a "no" of the road routes
OTHER_FAMILIES_YES = {"quel est le temps de trajet entre Lyon et Paris ?"}

# clear asks the parser leaves to the model (router-only)
ROUTE_ROUTER_YES = [
    ("Rennes Brest en voiture", {"from": "Rennes", "to": "Brest", "mode": "car"}),
    ("je pars de Lille pour Amiens en voiture, j'en ai pour combien ?", {"from": "Lille", "to": "Amiens",
                                                                         "mode": "car"}),
    ("Grenoble → Chambéry à vélo, ça prend combien ?", {"from": "Grenoble", "to": "Chambéry", "mode": "bike"}),
]  # fmt: skip


def _fold(v) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", str(v)).encode("ascii", "ignore").decode().lower()
    s = " ".join(s.replace("'", " ").split())
    return s.removeprefix("the ").removeprefix("la ").removeprefix("le ")


def args_match(got: dict, want: dict) -> bool:
    return all(k in got and _fold(got[k]) == _fold(v) for k, v in want.items())


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the map parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The route parser starts the expected route_travel call (and the map's straight line is not prefilled)."""
    q, want = item
    found = _found(q)
    pre = next((i for i in found if i.args), None)
    return bool(pre and pre.tool == "route_travel" and args_match(pre.args, want))


def touched(q: str) -> bool:
    """Any route_travel call started (a "no" must start none)."""
    return any(i.tool == "route_travel" and i.args for i in _found(q))
