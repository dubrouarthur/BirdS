"""Fuel-price family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``FUEL_YES``: (ask, arguments the fuel_prices call must carry): the cheapest stations for a fuel near a French
  commune, postcode or address, FR and EN; no ``fuel`` when the words name none (« prix des carburants à Lyon »);
- ``FUEL_NO``: the look-alikes: a price **over time or on average** (history, forecast, national average, why it
  rises, taxes, the barrel), the **cost of a trip** to compute, other energies (heating oil, electricity, a charging
  point), stations with no price asked (the map), opening hours, definitions, writing, files, another country;
- ``FUEL_PARSER_NO``: asks the parser leaves alone, without a veto (the model may choose the card);
- ``FUEL_ROUTER_YES``: clear asks the parser does not read (router-only).

Places are compared folded (case and accents aside); the fuel by its key.
"""

from __future__ import annotations

FUEL_YES = [
    ("prix du gazole à Lyon", {"place": "Lyon", "fuel": "gazole"}),
    ("station la moins chère près de Nantes pour du SP95", {"place": "Nantes", "fuel": "sp95"}),
    ("prix de l'essence à Brest", {"place": "Brest", "fuel": "e10"}),
    ("prix du SP98 à Annecy", {"place": "Annecy", "fuel": "sp98"}),
    ("où trouver du E85 pas cher à Toulouse ?", {"place": "Toulouse", "fuel": "e85"}),
    ("prix des carburants à Roubaix", {"place": "Roubaix"}),
    ("gazole le moins cher à Saint-Malo", {"place": "Saint-Malo", "fuel": "gazole"}),
    ("prix du diesel dans le 44000", {"place": "44000", "fuel": "gazole"}),
    ("combien coûte le SP95-E10 à La Rochelle ?", {"place": "La Rochelle", "fuel": "e10"}),
    ("station-service la moins chère à Limoges", {"place": "Limoges"}),
    ("prix du GPL à Rouen", {"place": "Rouen", "fuel": "gplc"}),
    ("tarif du sans plomb 98 à Grenoble", {"place": "Grenoble", "fuel": "sp98"}),
    ("prix du gazole au 12 rue de la République 69002 Lyon", {"place": "12 rue de la République 69002 Lyon", "fuel": "gazole"}),
    ("Prix du SP95-E10 à Roubaix", {"place": "Roubaix", "fuel": "e10"}),
    ("prix du superéthanol à Nîmes", {"place": "Nîmes", "fuel": "e85"}),
    ("cheapest diesel near Lille", {"place": "Lille", "fuel": "gazole"}),
    ("petrol prices in Bordeaux", {"place": "Bordeaux", "fuel": "e10"}),
    ("cheapest E85 in 44000", {"place": "44000", "fuel": "e85"}),
    ("SP98 price in Roubaix", {"place": "Roubaix", "fuel": "sp98"}),
]  # fmt: skip

FUEL_NO = [
    # over time, on average, the reasons
    "historique du prix du gazole à Lyon",
    "évolution du prix de l'essence en France",
    "prix moyen du gazole en France en janvier 2025",
    "pourquoi le prix de l'essence augmente ?",
    "le prix du gazole va-t-il baisser la semaine prochaine ? prévisions",
    "prix du baril de pétrole aujourd'hui",
    "quelle est la part des taxes dans le prix de l'essence ?",
    "fuel price history in France",
    "why are petrol prices rising?",
    # the cost of a trip: the calculator's
    "combien coûte un trajet de 450 km avec 6,5 L/100 et l'essence à 1,85 €",
    "budget carburant pour un trajet Paris-Lyon",
    # other energies
    "prix du fioul domestique à Rennes",
    "prix de l'électricité à Lyon",
    "bornes de recharge pas chères à Nantes",
    "prix des granulés de bois à Annecy",
    "heating oil prices in Lille",
    # opening hours
    "horaires de la station-service de Roubaix et prix du lavage",
    # definitions, writing, files
    "c'est quoi le SP95-E10 ?",
    "quelle différence entre le SP95 et le SP98 ?",
    "rédige un article sur le prix de l'essence à Marseille",
    "fais un graphique du prix du gazole à partir de ce fichier CSV",
    "write an essay on diesel prices in Lyon",
    # another country
    "prix de l'essence à Bruxelles",
    "cheapest diesel in London",
    # other cards
    "prix de l'immobilier à Lille",
    "cours de l'action TotalEnergies",
    "météo à Lyon demain",
    "prix d'un forfait de ski à la station de Chamonix",
]

# the parser starts nothing here, and the model may still choose the card: stations with no price asked (the map by
# default), a price with no place (the model asks or reads the place from the conversation; grounding checks it)
FUEL_PARSER_NO = [
    "station-service à Annecy",
    "une station service a cote de l'aeroport de nice",
    "prix du gazole aujourd'hui",
]

# clear asks the parser leaves to the model (router-only)
FUEL_ROUTER_YES = [
    ("je dois faire le plein à Vierzon, c'est où le plus intéressant pour du gazole ?", {"place": "Vierzon", "fuel": "gazole"}),
    ("à Calais, quelle pompe affiche le sans-plomb 98 le plus bas ?", {"place": "Calais", "fuel": "sp98"}),
    ("where should I fill up with diesel in Dijon?", {"place": "Dijon", "fuel": "gazole"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.router import fold
    from birds.harness.tools.opendata.fuel import fuel_key

    g, w = fold(str(got.get("place", ""))), fold(str(want.get("place", "")))
    return bool(g and w) and g == w and fuel_key(got.get("fuel")) == fuel_key(want.get("fuel"))


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected fuel_prices call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "fuel_prices" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any fuel_prices call started (a "no" must start none)."""
    return any(i.tool == "fuel_prices" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own fuel_prices call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("fuel_prices", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a fuel_prices decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("fuel_prices", {"place": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
