"""Tap-water family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``WATER_YES``: (ask, arguments the water_quality call must carry): the tap water of a French commune, its
  potability, nitrates, hardness, pesticides, bacteria, FR and EN, with capitals, lowercase and compound names;
- ``WATER_NO``: the look-alikes: sea or bathing water, bottled water, a bill or a price, one's own well or filter, a
  fountain to find (the map's), the air quality, a leak or a flood, writing and lessons about water, how-tos with no
  commune, a commune card or weather with no water word, a foreign city;
- ``WATER_ROUTER_YES``: clear asks the parser does not read (router-only).

Communes are compared folded (case and accents aside); « Havre » stands for « Le Havre » (geo.api finds it).
"""

from __future__ import annotations

WATER_YES = [
    ("l'eau du robinet est-elle potable à Lille ?", {"commune": "Lille"}),
    ("qualité de l'eau à Rennes", {"commune": "Rennes"}),
    ("qualité de l'eau du robinet à Quimper", {"commune": "Quimper"}),
    ("nitrates dans l'eau de Quimper", {"commune": "Quimper"}),
    ("y a-t-il des pesticides dans l'eau potable à Chartres ?", {"commune": "Chartres"}),
    ("l'eau est-elle calcaire à Marseille ?", {"commune": "Marseille"}),
    ("l'eau est-elle calcaire au Havre ?", {"commune": "Havre"}),
    ("peut-on boire l'eau du robinet à Saint-Martin-d'Hères ?", {"commune": "Saint-Martin-d'Hères"}),
    ("eau potable Saint-Malo", {"commune": "Saint-Malo"}),
    ("qualité de l'eau à La Rochelle", {"commune": "La Rochelle"}),
    ("eau du robinet à nantes, elle est bonne ?", {"commune": "nantes"}),
    ("analyse de l'eau à Roubaix", {"commune": "Roubaix"}),
    ("dureté de l'eau à Toulouse", {"commune": "Toulouse"}),
    ("l'eau est-elle chlorée à Bordeaux ?", {"commune": "Bordeaux"}),
    ("je viens d'emménager à Vannes, l'eau du robinet est-elle buvable ?", {"commune": "Vannes"}),
    ("tap water quality in Lyon", {"commune": "Lyon"}),
    ("is the tap water safe to drink in Bordeaux?", {"commune": "Bordeaux"}),
    ("drinking water quality in Strasbourg", {"commune": "Strasbourg"}),
    ("water hardness in Grenoble", {"commune": "Grenoble"}),
    ("nitrates in the drinking water of Rennes", {"commune": "Rennes"}),
]  # fmt: skip

WATER_NO = [
    # how-tos and lessons with no commune: the model writes
    "comment purifier l'eau ?",
    "pourquoi l'eau du robinet a un goût de chlore ?",
    "c'est quoi une eau potable ?",
    "comment savoir si l'eau est calcaire ?",
    "how do I make tap water safe to drink?",
    # writing about water: the water is a subject
    "rédige un article sur la qualité de l'eau à Lille",
    "écris un mail au syndic : l'eau du robinet est trouble à Rennes",
    "fais une présentation sur l'eau potable en France",
    "write an essay on drinking water quality in Lyon",
    "prépare un quiz sur l'eau du robinet",
    # not the tap water of a commune
    "eau de mer à Biarritz",
    "qualité de l'eau de baignade à Arcachon",
    "qualité de l'eau de la piscine de Lille",
    "quelle eau en bouteille choisir à Lyon ?",
    "prix de l'eau à Lille",
    "facture d'eau trop élevée à Rennes",
    "qualité de l'eau de mon puits à Rennes",
    "mon filtre à eau est-il efficace à Paris ?",
    "fontaines d'eau potable à Paris",
    "où trouver un point d'eau potable à Lyon ?",
    "qualité de l'air à Lyon",
    "air quality in Paris today",
    "dégât des eaux à Nantes, que faire ?",
    "fuite d'eau à Bordeaux",
    "restrictions d'eau à Toulouse cet été",
    "eau de Cologne",
    "is the tap water safe to drink in London?",
    "qualité de l'eau à Bruxelles",
    # other cards with no water word
    "code postal de Roubaix",
    "population de Lille",
    "météo à Rennes demain",
    "restaurants près de la gare de Lille",
    "combien de temps Paris-Lyon en voiture",
]

# clear asks the parser leaves to the model (router-only)
WATER_ROUTER_YES = [
    ("on part s'installer à Annecy avec un bébé, est-ce que je peux préparer les biberons avec l'eau du robinet là-bas "
     "ou il vaut mieux acheter de l'eau ?", {"commune": "Annecy"}),
    ("Lorient : il y a eu des soucis de nitrates dans le réseau d'eau ces derniers mois ?", {"commune": "Lorient"}),
    ("dernier contrôle sanitaire de l'ARS sur le réseau de Besançon, c'était quoi le résultat ?",
     {"commune": "Besançon"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.router import fold

    return fold(str(got.get("commune", ""))) == fold(str(want.get("commune", "")))


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected water_quality call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "water_quality" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any water_quality call started (a "no" must start none)."""
    return any(i.tool == "water_quality" and i.args for i in _found(q))
