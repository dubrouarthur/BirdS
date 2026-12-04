"""Energy family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py): the
French electricity mix right now and the next greener slot (energy_now, RTE éCO2mix).

- ``ENERGY_YES``: (ask, the ``when`` the energy_now call must carry): is the electricity green now, the carbon of
  the grid, the greener hours, when to run a washing machine, a dishwasher, charge a car, FR and EN;
- ``ENERGY_NO``: the look-alikes: « vert » the colour or the party, the figurative energy, Bird's own consumption
  (the footprint panel's), prices, tariffs, off-peak hours and bills, one's own meter, power cuts and Ecowatt,
  another country's grid, history and statistics, writing and lessons, timing asks that are not about energy (a
  wash dry by the morning), the weather and other cards;
- ``ENERGY_ROUTER_YES``: clear asks the parser leaves to the model (router-only).

Worded apart from the training templates (scripts/build_tools_mix.py, birds/synth/tools_v2.py).
"""

from __future__ import annotations

ENERGY_YES = [
    ("l'électricité est-elle verte en ce moment ?", "next"),
    ("est-ce que l'électricité est décarbonée maintenant ?", "next"),
    ("le mix électrique français en ce moment", "next"),
    ("combien de CO2 par kWh pour l'électricité en ce moment ?", "next"),
    ("intensité carbone de l'électricité aujourd'hui", "today"),
    ("l'électricité est propre là tout de suite ?", "next"),
    ("c'est quoi l'heure verte aujourd'hui ?", "today"),
    ("quand l'électricité sera-t-elle la plus verte demain ?", "tomorrow"),
    ("éco2mix maintenant", "next"),
    ("y a-t-il beaucoup de renouvelables dans l'électricité actuellement ?", "next"),
    ("l'électricité est-elle carbonée ce soir ?", "tonight"),
    ("quand lancer ma machine ce soir ?", "tonight"),
    ("quand lancer ma machine à laver pour polluer moins ?", "next"),
    ("à quelle heure lancer le lave-vaisselle cette nuit ?", "tonight"),
    ("meilleur moment pour recharger ma voiture électrique demain ?", "tomorrow"),
    ("quand recharger ma voiture pour que ce soit le plus vert ?", "next"),
    ("quel est le meilleur créneau pour lancer mes calculs aujourd'hui ?", "today"),
    ("je lance ma lessive maintenant ou plutôt ce soir ?", "tonight"),
    ("quand faire tourner le sèche-linge demain ?", "tomorrow"),
    ("l'électricité en France est-elle bas carbone en ce moment ?", "next"),
    ("Électricité verte maintenant ?", "next"),
    ("electricite decarbonee en ce moment", "next"),
    ("is French electricity green right now?", "next"),
    ("is the grid low-carbon at the moment?", "next"),
    ("carbon intensity of electricity in France now", "next"),
    ("when should I run my dishwasher tonight?", "tonight"),
    ("best time to charge my car tomorrow?", "tomorrow"),
    ("when is electricity the greenest today?", "today"),
    ("what's the power mix right now?", "next"),
    ("when should I run my washing machine to use cleaner electricity?", "next"),
]  # fmt: skip

ENERGY_NO = [
    # « vert » the colour, the party, the food
    "mets le titre en vert",
    "quelle couleur verte pour mon logo ?",
    "les Verts ont gagné les élections ?",
    "recette de thé vert glacé",
    "j'ai eu le feu vert de mon chef",
    "fais un graphique en vert de mes ventes",
    # the figurative energy
    "je manque d'énergie le matin, des conseils ?",
    "boisson énergisante ou café ?",
    "elle est pleine d'énergie aujourd'hui",
    # Bird's own consumption: the footprint panel
    "Bird consomme combien d'électricité ?",
    "combien d'énergie consomme une requête Bird ?",
    "ta consommation d'énergie par réponse ?",
    "how much energy do you use per answer?",
    "quelle est l'empreinte carbone de Bird ?",
    "ChatGPT consomme combien d'électricité ?",
    # prices, tariffs, one's own meter, power cuts
    "prix de l'électricité en ce moment",
    "quand sont les heures creuses ?",
    "quand lancer ma machine en heures creuses ?",
    "ma facture d'électricité a doublé",
    "quel fournisseur d'électricité verte choisir ?",
    "jour Tempo rouge demain ?",
    "risque de coupure d'électricité cet hiver ?",
    "ma consommation d'électricité sur mon Linky",
    "electricity price today in France",
    "is there a power cut in Lyon?",
    # another country, history, statistics
    "l'électricité est-elle verte en Allemagne en ce moment ?",
    "is the UK grid green right now?",
    "part du nucléaire dans l'électricité en 2023",
    "évolution des émissions de CO2 de l'électricité depuis 2010",
    "French electricity carbon intensity last year",
    # writing and lessons
    "rédige un article sur l'électricité verte",
    "écris un post LinkedIn sur l'heure verte",
    "c'est quoi le mix électrique ?",
    "comment fonctionne une centrale nucléaire ?",
    "explique-moi l'intensité carbone",
    "fais une présentation sur les énergies renouvelables",
    "write an essay on renewable electricity",
    "what is a low-carbon grid?",
    # timing asks that are not about energy
    "quand lancer ma machine pour que le linge soit sec demain matin ?",
    "combien de temps dure le programme éco du lave-vaisselle ?",
    "à quelle température laver mes draps ?",
    # other cards and plain asks
    "météo à Lyon ce soir",
    "l'eau du robinet est-elle potable à Lille ?",
    "voiture électrique ou hybride, laquelle choisir ?",
    "combien de panneaux solaires pour une maison ?",
    "le cours de l'action EDF",
    "fais-moi mon brief du matin",
    "restaurants près de la gare de Lyon",
]

# clear asks the parser leaves to the model (router-only)
ENERGY_ROUTER_YES = [
    ("j'ai un gros entraînement de modèle à lancer, c'est mieux de le faire tourner maintenant ou d'attendre que le "
     "réseau soit moins chargé en gaz ?", "next"),
    ("en ce moment la France produit surtout avec quoi, nucléaire, éolien, gaz ?", "next"),
    ("on veut faire tourner notre four industriel aux heures où le réseau émet le moins, c'est quand demain ?",
     "tomorrow"),
    # the veto's former false blocks (code, « je consomme », "the grid uses", a summary of the mix now)
    ("quand lancer mon script Python ce soir quand l'électricité est la plus verte ?", "tonight"),
    ("when should I run my training script tonight when the grid is greenest?", "tonight"),
    ("Est-ce que tu sais si l'électricité que je consomme en ce moment est verte ?", "next"),
    ("Can you tell me when the grid uses the least gas today?", "today"),
    ("Résume-moi le mix électrique actuel", "next"),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: str | dict) -> bool:
    w = want.get("when", "next") if isinstance(want, dict) else want
    return str(got.get("when", "next")) == w


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected energy_now call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "energy_now" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any energy_now call started (a "no" must start none)."""
    return any(i.tool == "energy_now" and i.args for i in _found(q))
