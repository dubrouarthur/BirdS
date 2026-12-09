"""Natural-risks family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``RISKS_YES``: (ask, arguments the natural_risks call must carry): the natural and technological risks known at
  a French address or in a French commune (flood, earthquake, clay, radon, ground movement, Seveso sites), FR and EN;
- ``RISKS_NO``: the look-alikes: the other « risques » (credit, project, health, cyber), the news and the live alerts
  (an earthquake yesterday, a flood warning today), insurance and claims, prevention how-tos and definitions,
  writing and lessons, another country, a forecast or a commune card with no risk word;
- ``RISKS_ROUTER_YES``: clear asks the parser does not read (router-only).

Places are compared folded (case and accents aside); for an address, the street number and the town must both be in
the argument.
"""

from __future__ import annotations

RISKS_YES = [
    ("risques naturels à Roubaix", {"place": "Roubaix"}),
    ("quels sont les risques naturels à Chamonix ?", {"place": "Chamonix"}),
    ("risque d'inondation à Marseille", {"place": "Marseille"}),
    ("risques naturels et technologiques à Rouen", {"place": "Rouen"}),
    ("risque sismique à Nice", {"place": "Nice"}),
    ("zone inondable à Nîmes", {"place": "Nîmes"}),
    ("radon à Limoges", {"place": "Limoges"}),
    ("retrait-gonflement des argiles à Toulouse", {"place": "Toulouse"}),
    ("mouvements de terrain à Grenoble", {"place": "Grenoble"}),
    ("risques majeurs à Saint-Malo", {"place": "Saint-Malo"}),
    ("sites Seveso à Dunkerque", {"place": "Dunkerque"}),
    ("risques industriels à La Rochelle", {"place": "La Rochelle"}),
    ("risque d'inondation à orléans", {"place": "orléans"}),
    ("risques naturels au 20 avenue de Ségur 75007 Paris", {"place": "20 avenue de Ségur 75007 Paris"}),
    ("risque d'inondation au 12 rue de la République 69002 Lyon", {"place": "12 rue de la République 69002 Lyon"}),
    ("natural risks in Roubaix", {"place": "Roubaix"}),
    ("flood risk in Nice", {"place": "Nice"}),
    ("earthquake risk in Grenoble", {"place": "Grenoble"}),
    ("natural hazards in Bordeaux", {"place": "Bordeaux"}),
    ("radon risk in Rennes", {"place": "Rennes"}),
]  # fmt: skip

RISKS_NO = [
    # definitions, lessons and how-tos: the model writes
    "c'est quoi le radon ?",
    "comment se protéger d'une inondation ?",
    "qu'est-ce qu'un site Seveso ?",
    "pourquoi y a-t-il des séismes ?",
    "what is a flood plain?",
    "how to prepare for an earthquake?",
    # writing, code: the risk is a subject
    "rédige un article sur les risques naturels à Nice",
    "écris un mail à mon propriétaire sur le risque d'inondation à Lyon",
    "fais une présentation sur les risques majeurs en France",
    "write an essay on flood risk in Nice",
    "prépare un quiz sur le risque sismique",
    # the other risks
    "risque de crédit d'une PME",
    "analyse de risques d'un projet informatique",
    "matrice des risques pour mon projet",
    "risques psychosociaux au travail",
    "risque cardiovasculaire après 50 ans",
    "risk management framework for a startup",
    "quels sont les risques d'investir en bourse ?",
    # the news and the live alerts: a register of known exposure, never what is happening now
    "séisme au Japon hier",
    "vigilance crues à Nantes aujourd'hui",
    "y a-t-il une alerte inondation à Lyon en ce moment ?",
    "inondations à Valence : bilan",
    "earthquake in Turkey today",
    # insurance, claims, works, a detector
    "indemnisation catastrophe naturelle à Nice",
    "mon assurance couvre-t-elle le risque d'inondation à Lyon ?",
    "prix d'un détecteur de radon",
    "devis pour des travaux contre le retrait-gonflement des argiles",
    # another country: the register covers France only
    "flood risk in Bangladesh",
    "zone sismique de Tokyo",
    "risque sismique en Italie",
    "earthquake risk in San Francisco",
    # other cards with no risk word
    "météo à Nice demain",
    "code postal de Roubaix",
    "qualité de l'eau à Rennes",
    "combien de temps Paris-Lyon en voiture",
    "restaurants près de la gare de Lille",
]

# clear asks the parser leaves to the model (router-only)
RISKS_ROUTER_YES = [
    ("on visite une maison à Vaison-la-Romaine samedi, le terrain peut-il être sous l'eau ou bouger avec la "
     "sécheresse ?", {"place": "Vaison-la-Romaine"}),
    ("avant de signer pour un appartement à Lourdes, je voudrais savoir à quoi le secteur est exposé côté "
     "tremblements de terre et crues", {"place": "Lourdes"}),
    ("we are buying a house in Arles: is the area prone to flooding or ground movement?", {"place": "Arles"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    """The same commune, or the same address (every word of the expected place is in the argument)."""
    from birds.harness.router import fold

    g, w = fold(str(got.get("place", ""))), fold(str(want.get("place", "")))
    return bool(g and w) and (g == w or all(p in g.split() for p in w.split()))


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected natural_risks call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "natural_risks" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any natural_risks call started (a "no" must start none)."""
    return any(i.tool == "natural_risks" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own natural_risks call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("natural_risks", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a natural_risks decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("natural_risks", {"place": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
