"""Air-quality family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``AIR_YES``: (ask, arguments the air_quality call must carry): the outdoor air or the pollens at a place, now or
  over the coming days, FR and EN, in France and abroad, with capitals, lowercase and compound names;
- ``AIR_NO``: the look-alikes: the air indoors, an airline, a laptop, another pollution (water, soil, noise), bee
  pollen, a treatment or a symptom (never medical advice), history, rankings and statistics, a sensor to buy,
  writing, code and lessons, a definition with no place, a forecast or a commune card with no air word;
- ``AIR_ROUTER_YES``: clear asks the parser does not read (router-only).

Places are compared folded (case and accents aside).
"""

from __future__ import annotations

AIR_YES = [
    ("qualité de l'air à Lyon", {"place": "Lyon"}),
    ("quelle est la qualité de l'air à Lille aujourd'hui ?", {"place": "Lille"}),
    ("qualité de l'air à Paris demain", {"place": "Paris"}),
    ("pollution de l'air à Marseille", {"place": "Marseille"}),
    ("y a-t-il un pic de pollution à Grenoble ?", {"place": "Grenoble"}),
    ("indice atmo à Strasbourg", {"place": "Strasbourg"}),
    ("particules fines à Annecy en ce moment", {"place": "Annecy"}),
    ("pollens à Nantes cette semaine", {"place": "Nantes"}),
    ("y a-t-il des pollens de bouleau à Rennes ?", {"place": "Rennes"}),
    ("pollen de graminées à Toulouse demain", {"place": "Toulouse"}),
    ("l'air est-il pollué à Rouen ?", {"place": "Rouen"}),
    ("qualité de l'air à Saint-Étienne", {"place": "Saint-Étienne"}),
    ("qualité de l'air à La Rochelle ce week-end", {"place": "La Rochelle"}),
    ("qualité de l'air à bordeaux", {"place": "bordeaux"}),
    ("taux d'ozone à Nice", {"place": "Nice"}),
    ("qualité de l'air à Milan", {"place": "Milan"}),
    ("air quality in Paris today", {"place": "Paris"}),
    ("air quality in Berlin", {"place": "Berlin"}),
    ("air pollution in Delhi right now", {"place": "Delhi"}),
    ("pollen in Madrid this week", {"place": "Madrid"}),
    ("is the air clean in Lyon?", {"place": "Lyon"}),
    ("what's the AQI in London?", {"place": "London"}),
]  # fmt: skip

AIR_NO = [
    # definitions, lessons and how-tos with no place: the model writes
    "c'est quoi les PM2,5 ?",
    "comment est calculé l'indice de qualité de l'air ?",
    "pourquoi l'air est pollué en hiver ?",
    "comment réduire la pollution de l'air ?",
    "what is the AQI?",
    "how does ozone form?",
    # writing, code: the air is a subject
    "rédige un article sur la qualité de l'air à Lyon",
    "écris un mail à la mairie sur la pollution de l'air à Lille",
    "fais une présentation sur la pollution atmosphérique",
    "write an essay on air pollution in Delhi",
    "script python pour lire un capteur de particules fines",
    # not the outdoor air of a place
    "qualité de l'air intérieur dans les bureaux à Paris",
    "quel purificateur d'air choisir ?",
    "meilleur capteur de qualité de l'air pour la maison",
    "billet Air France pour Lyon",
    "prix du MacBook Air à Paris",
    "climatisation en panne à Marseille",
    "il y a un courant d'air dans mon salon",
    "pollution de l'eau à Brest",
    "pollution sonore à Paris",
    "sols pollués à Roubaix",
    "pollen d'abeille bio à Lyon, où en acheter ?",
    "pollinisation des pommiers à Angers",
    # health: never a card, never medical advice
    "que prendre contre l'allergie au pollen à Lyon ?",
    "quel traitement pour le rhume des foins ?",
    "symptômes d'une allergie aux pollens",
    # history, rankings, statistics, rules
    "ville la plus polluée de France",
    "évolution de la pollution de l'air à Paris depuis 2010",
    "most polluted city in the world",
    "vignette Crit'Air à Lyon",
    "combien de morts à cause de la pollution de l'air à Paris ?",
    # other cards with no air word
    "météo à Lyon demain",
    "qualité de l'eau à Rennes",
    "code postal de Roubaix",
    "combien de temps Paris-Lyon en voiture",
]

# clear asks the parser leaves to the model (router-only)
AIR_ROUTER_YES = [
    ("je vais courir demain matin le long des quais à Bordeaux, est-ce que ça vaut le coup niveau pollution ou il "
     "vaut mieux attendre ?", {"place": "Bordeaux"}),
    ("mon fils est allergique aux graminées, ça donne quoi sur Clermont-Ferrand ces prochains jours ?",
     {"place": "Clermont-Ferrand"}),
    ("planning a long walk in Rome on Thursday: will the air be OK to breathe outside?", {"place": "Rome"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list (bench_water.WATER_NO: the air is not tap water)
OTHER_FAMILIES_YES: set[str] = {"qualité de l'air à Lyon", "air quality in Paris today"}


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.router import fold

    return fold(str(got.get("place", ""))) == fold(str(want.get("place", "")))


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected air_quality call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "air_quality" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any air_quality call started (a "no" must start none)."""
    return any(i.tool == "air_quality" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own air_quality call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("air_quality", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a air_quality decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("air_quality", {"place": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
