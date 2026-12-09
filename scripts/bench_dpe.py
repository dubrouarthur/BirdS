"""Energy-label (DPE) family of the trigger bench (scripts/trigger_bench.py) and of the router dataset
(router_data.py).

- ``DPE_YES``: (ask, arguments the energy_label call must carry): how the energy performance diagnostics of a French
  commune or postcode spread over the labels A to G, the share of « passoires thermiques », FR and EN;
- ``DPE_NO``: the look-alikes: **one dwelling** (an address, « mon DPE », a diagnostic number: never looked up), the
  diagnostic as a service (its price, a diagnostician, its validity), the law and renovation works, an appliance's
  energy label, definitions, writing, another country, the grid's mix and other cards with no label word; and the
  files Bird Runner would take (« analyse ce CSV de DPE »: never this card);
- ``DPE_ROUTER_YES``: clear asks the parser does not read (router-only).

Places are compared folded (case and accents aside).
"""

from __future__ import annotations

DPE_YES = [
    ("DPE moyen à Roubaix", {"place": "Roubaix"}),
    ("répartition des étiquettes énergie dans le 75011", {"place": "75011"}),
    ("combien de passoires thermiques à Lille ?", {"place": "Lille"}),
    ("étiquettes DPE à Nîmes", {"place": "Nîmes"}),
    ("part des passoires énergétiques à Marseille", {"place": "Marseille"}),
    ("répartition des DPE à Saint-Malo", {"place": "Saint-Malo"}),
    ("classe énergétique des logements à Grenoble", {"place": "Grenoble"}),
    ("passoires thermiques à La Rochelle", {"place": "La Rochelle"}),
    ("combien de logements classés F ou G à Rouen ?", {"place": "Rouen"}),
    ("diagnostics de performance énergétique à Limoges : répartition par étiquette", {"place": "Limoges"}),
    ("étiquettes énergétiques des logements dans le 59100", {"place": "59100"}),
    ("passoires énergétiques dans le 13001", {"place": "13001"}),
    ("Roubaix : combien de logements F et G ?", {"place": "Roubaix"}),
    ("dpe à orléans", {"place": "orléans"}),
    ("energy labels in Roubaix", {"place": "Roubaix"}),
    ("energy performance certificates in Lille", {"place": "Lille"}),
    ("EPC ratings in Bordeaux", {"place": "Bordeaux"}),
    ("energy sieves in Nice", {"place": "Nice"}),
]  # fmt: skip

DPE_NO = [
    # one dwelling: an address, one's own, a diagnostic number. Never looked up
    "DPE du 12 rue de la Paix 75002 Paris",
    "quelle est l'étiquette énergie du 20 avenue de Ségur 75007 Paris ?",
    "mon DPE est F, puis-je louer ?",
    "le DPE de mon appartement à Lille est-il bon ?",
    "retrouve le DPE 2159E0123456A",
    "energy label of 10 rue Nationale 59000 Lille",
    # the diagnostic as a service, the law, works
    "combien coûte un DPE ?",
    "trouver un diagnostiqueur DPE à Lyon",
    "durée de validité d'un DPE",
    "un logement classé G peut-il être loué en 2027 ?",
    "quelles aides pour sortir d'une passoire thermique ?",
    "comment est calculé le DPE ?",
    "travaux pour passer de F à D",
    "is an energy performance certificate mandatory to sell?",
    # definitions and lessons
    "c'est quoi une passoire thermique ?",
    "qu'est-ce que le DPE ?",
    "what is an energy performance certificate?",
    # writing, code
    "rédige une annonce avec l'étiquette énergie D pour un studio à Lille",
    "écris un article sur les passoires thermiques à Marseille",
    "write an essay on energy labels in France",
    # appliances and cars
    "étiquette énergie d'un frigo",
    "classe énergétique d'un lave-linge",
    "energy label of a washing machine",
    # another country
    "EPC ratings in London",
    "passoires thermiques en Belgique",
    # files and code: Bird Runner's or the analysis tools', never this card
    "analyse ce CSV de DPE et fais un graphique par étiquette",
    "calcule en Python la médiane des consommations de ce fichier DPE",
    # other cards with no label word
    "l'électricité est-elle verte en ce moment ?",
    "risques naturels à Roubaix",
    "prix de l'immobilier à Lille",
    "code postal de Roubaix",
    "météo à Lille demain",
]

# clear asks the parser leaves to the model (router-only)
DPE_ROUTER_YES = [
    ("on cherche à acheter à Vierzon : les logements y sont-ils plutôt bien ou mal notés côté énergie ?",
     {"place": "Vierzon"}),
    ("dans le 69003, c'est plutôt du C, du D ou du E sur les diagnostics énergétiques ?", {"place": "69003"}),
    ("are homes in Calais mostly poorly rated on the energy scale?", {"place": "Calais"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    from birds.harness.router import fold

    g, w = fold(str(got.get("place", ""))), fold(str(want.get("place", "")))
    return bool(g and w) and g == w


def _lang(q: str) -> str:
    from birds.harness.agent import detect_lang

    return "en" if detect_lang(q) == "en" else "fr"


def _found(q: str):
    """What the harness starts for these words (the agent's parsers, then the open-data merge, as Agent.run)."""
    from birds.harness import intents, opendata_intents

    lang = _lang(q)
    return opendata_intents.merge(intents.detect(q, False, lang), q, False, lang)


def started(item) -> bool:
    """The parser starts the expected energy_label call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "energy_label" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any energy_label call started (a "no" must start none)."""
    return any(i.tool == "energy_label" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own energy_label call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("energy_label", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops an energy_label decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("energy_label", {"place": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
