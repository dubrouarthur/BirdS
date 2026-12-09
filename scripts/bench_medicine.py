"""Medicine family of the trigger bench (scripts/trigger_bench.py) and of the router dataset (router_data.py).

- ``MED_YES``: (ask, arguments the find_medicine call must carry): the official reference card of a **named**
  medicine (its reimbursement, its active substance, its prescription status, its generic group, the HAS opinion),
  FR and EN;
- ``MED_NO``: the look-alikes the veto refuses whatever the model proposes: **advice with no medicine named** (what
  to take, a dose, a treatment for a symptom), definitions (« c'est quoi un générique ? »), writing and code, illegal
  drugs, animals, a film's credits, the pharma market, and cards with none of the family's words;
- ``MED_ADVICE_NAMED``: advice asks that do name a medicine (« puis-je prendre du Doliprane avec de l'alcool ? »):
  the parser never starts a card on them; the model may show the reference card (not vetoed) and the tool's text
  forbids any advice;
- ``MED_ROUTER_YES``: clear asks the parser does not read (router-only): a lower-case name, « c'est quoi le … ».

Names are compared by their words (case, accents and « mg » aside), as the database's search reads them.
"""

from __future__ import annotations

MED_YES = [
    ("le Doliprane 1000 mg est-il remboursé ?", {"name": "Doliprane 1000 mg"}),
    ("fiche du médicament Spasfon", {"name": "Spasfon"}),
    ("quel est le principe actif du Spasfon ?", {"name": "Spasfon"}),
    ("générique du Clamoxyl 1 g", {"name": "Clamoxyl 1 g"}),
    ("le médicament ozempic est-il sur ordonnance ?", {"name": "ozempic"}),
    ("Spasfon : sur ordonnance ?", {"name": "Spasfon"}),
    ("SMR du Levothyrox", {"name": "Levothyrox"}),
    ("prix du Levothyrox 50 microgrammes", {"name": "Levothyrox 50 microgrammes"}),
    ("composition du paracétamol 500 mg", {"name": "paracétamol 500 mg"}),
    ("fiche du Doliprane 1000 mg, comprimé effervescent sécable",
     {"name": "Doliprane 1000 mg comprimé effervescent sécable"}),
    ("substance active de l'Advil 200 mg", {"name": "Advil 200 mg"}),
    ("le Skenan est-il vendu sans ordonnance ?", {"name": "Skenan"}),
    ("quel laboratoire fabrique le Doliprane 500 mg ?", {"name": "Doliprane 500 mg"}),
    ("taux de remboursement de l'amoxicilline 1 g", {"name": "amoxicilline 1 g"}),
    ("rupture de stock d'amoxicilline 1 g ?", {"name": "amoxicilline 1 g"}),
    ("avis de la HAS sur l'Ozempic 1 mg", {"name": "Ozempic 1 mg"}),
    ("is Clamoxyl 1 g prescription-only?", {"name": "Clamoxyl 1 g"}),
    ("what is the active ingredient of Advil 200 mg?", {"name": "Advil 200 mg"}),
    ("is the medicine Spasfon reimbursed in France?", {"name": "Spasfon"}),
    ("generic of Clamoxyl 1 g", {"name": "Clamoxyl 1 g"}),
]  # fmt: skip

MED_NO = [
    # advice with no medicine named: what to take, a treatment for a symptom. Never a card
    "que prendre contre le mal de tête ?",
    "quel médicament contre la toux ?",
    "quel antidouleur prendre pour une rage de dents ?",
    "j'ai de la fièvre, qu'est-ce que je peux prendre ?",
    "quelle dose pour un enfant de 20 kg ?",
    "what should I take for a headache?",
    "which painkiller is best for back pain?",
    # definitions and lessons with no medicine named
    "c'est quoi un générique ?",
    "qu'est-ce que le SMR ?",
    "comment fonctionne un antibiotique ?",
    "what is a generic medicine?",
    # writing, code
    "rédige un article sur les médicaments génériques",
    "écris un mail à mon médecin pour renouveler mon ordonnance",
    "write an essay about the price of medicines",
    "fais un tableau des médicaments remboursés",
    # the other drugs, animals, credits, the market
    "le cannabis est-il un médicament ?",
    "quel médicament pour mon chien ?",
    "générique du film Titanic",
    "cours de l'action Sanofi",
    "chiffre d'affaires de l'industrie pharmaceutique",
    "generic type in TypeScript",
    # other cards with none of the family's words
    "météo à Nice demain",
    "qualité de l'air à Lyon",
    "pharmacie de garde près de moi",
    "combien de temps Paris-Lyon en voiture",
    "congé paternité salarié",
]

# advice that names a medicine: never prefilled; the model may show the reference card, the tool forbids advice
MED_ADVICE_NAMED = [
    ("puis-je prendre du Doliprane avec de l'alcool ?", {"name": "Doliprane"}),
    ("combien de Doliprane 1000 mg par jour ?", {"name": "Doliprane 1000 mg"}),
    ("effets secondaires du Spasfon", {"name": "Spasfon"}),
    ("can I take Advil 200 mg while pregnant?", {"name": "Advil 200 mg"}),
]  # fmt: skip

# clear asks the parser leaves to the model (router-only)
MED_ROUTER_YES = [
    ("doliprane est-il remboursé ?", {"name": "doliprane"}),
    ("c'est quoi le Spasfon ?", {"name": "Spasfon"}),
    ("mon pharmacien m'a parlé du Levothyrox 75, qui le fabrique et est-ce qu'il existe en plusieurs dosages ?",
     {"name": "Levothyrox 75"}),
    ("what is Ozempic and who makes it?", {"name": "Ozempic"}),
]  # fmt: skip

# asks of this family that sit in another family's "no" list: none today
OTHER_FAMILIES_YES: set[str] = set()


def args_match(got: dict, want: dict) -> bool:
    """The same name by its words (« Doliprane 1000 mg » and « doliprane 1000 » are one)."""
    from birds.harness.medicines_index import tokens

    g, w = tokens(str(got.get("name", ""))), tokens(str(want.get("name", "")))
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
    """The parser starts the expected find_medicine call, and no other card before it."""
    q, want = item
    pre = [i for i in _found(q) if i.args]
    return bool(pre and pre[0].tool == "find_medicine" and args_match(pre[0].args, want))


def touched(q: str) -> bool:
    """Any find_medicine call started (a "no" must start none)."""
    return any(i.tool == "find_medicine" and i.args for i in _found(q))


def not_vetoed(item) -> bool:
    """The router's own find_medicine call for a real ask passes the veto and is grounded in the user's words."""
    from birds.harness import opendata_route, router

    q, want = item
    call = router.Call("find_medicine", dict(want))
    return not router.veto_reason(call, q, lang=_lang(q)) and not opendata_route.ground(call, q, "")


def vetoed(q: str) -> bool:
    """The router's veto drops a find_medicine decision for these words (a "no" must be vetoed)."""
    from birds.harness import router

    call = router.Call("find_medicine", {"name": q[:80]})
    return bool(router.veto_reason(call, q, lang=_lang(q)))
